import os
import unittest
from datetime import date, datetime
from unittest.mock import patch

os.environ.setdefault("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/politmus_test")

import bill_summaries
from bill_summaries import apply_summaries, latest_version, sync_summaries
from database import SessionLocal, engine
from models import Bill
from services.bill_versions import amended_since_summary


def item(desc, action, text, updated="2026-01-01T00:00:00Z", number="1"):
    return {
        "actionDesc": desc, "actionDate": action, "text": text, "updateDate": updated,
        "bill": {"congress": 997, "type": "HR", "number": number},
    }


INTRODUCED = item("Introduced in House", "2025-04-09", "<p>Creates a veterans committee.</p>")
PASSED = item("Passed House", "2026-02-11", "<p>Requires voter ID.</p>")


class ApplySummariesTests(unittest.TestCase):
    def test_newest_version_is_by_action_not_by_edit(self):
        edited_later = {**INTRODUCED, "updateDate": "2026-12-01T00:00:00Z"}
        self.assertIs(latest_version([edited_later, PASSED]), PASSED)
        reported = item("Reported to House", "2025-04-09", "<p>Reported.</p>")
        self.assertIs(latest_version([reported, edited_later]), reported)
        self.assertIsNone(latest_version([item("Passed House", "2026-02-11", " ")]))
        self.assertIsNone(latest_version(None))

    def test_a_bill_moves_to_the_new_version_and_keeps_the_first(self):
        bill = Bill(id="997-hr-1")
        self.assertTrue(apply_summaries(bill, [INTRODUCED]))
        self.assertEqual((bill.summary_version, bill.introduced_summary), ("Introduced in House", None))
        # The feed carries only the new version.
        self.assertTrue(apply_summaries(bill, [PASSED]))
        self.assertEqual(bill.summary, PASSED["text"])
        self.assertEqual((bill.summary_version, bill.summary_version_date), ("Passed House", date(2026, 2, 11)))
        self.assertEqual(bill.introduced_summary, INTRODUCED["text"])

    def test_an_edit_to_an_older_version_does_not_replace_the_summary(self):
        bill = Bill(id="997-hr-1")
        apply_summaries(bill, [INTRODUCED, PASSED])
        self.assertFalse(apply_summaries(bill, [{**INTRODUCED, "text": "<p>Creates a VA panel.</p>"}]))
        self.assertEqual((bill.summary, bill.summary_version), (PASSED["text"], "Passed House"))
        self.assertEqual(bill.introduced_summary, "<p>Creates a VA panel.</p>")

    def test_a_bill_stored_before_versions_catches_up(self):
        bill = Bill(id="997-hr-1", summary=INTRODUCED["text"])
        self.assertTrue(apply_summaries(bill, [PASSED, INTRODUCED]))
        self.assertEqual((bill.summary, bill.introduced_summary), (PASSED["text"], INTRODUCED["text"]))

    def test_markup_only_edits_are_not_changes(self):
        bill = Bill(id="997-hr-1", summary="<p>Requires&nbsp;voter ID.</p>")
        self.assertFalse(apply_summaries(bill, [PASSED]))
        self.assertEqual(bill.summary, "<p>Requires&nbsp;voter ID.</p>")
        self.assertEqual(bill.summary_version, "Passed House")
        same = item("Introduced in House", "2025-04-09", "Requires voter ID.")
        apply_summaries(bill, [same])
        self.assertIsNone(bill.introduced_summary)


class AmendedSinceSummaryTests(unittest.TestCase):
    def check(self, text, day="2026-02-11", version="Introduced in House"):
        return amended_since_summary(version, date(2025, 4, 9), [{"date": day, "text": text}])

    def test_amended_passage_after_the_introduced_summary(self):
        for text in (
            "On motion to suspend the rules and pass the bill, as amended Agreed to by voice vote.",
            "Passed Senate with an amendment by Unanimous Consent.",
            "On passage Passed by the Yeas and Nays: 218 - 213 (Roll no. 69). "
            "(text of amendment in the nature of a substitute: CR H123)",
        ):
            self.assertEqual(self.check(text), date(2026, 2, 11), text)

    def test_current_or_unamended_bills(self):
        self.assertIsNone(self.check("Passed Senate without amendment by Unanimous Consent."))
        self.assertIsNone(self.check("Reported (Amended) by the Committee on Judiciary."))
        self.assertIsNone(self.check("Passed Senate with an amendment.", version="Passed Senate"))
        self.assertIsNone(self.check("Passed Senate with an amendment.", version=None))
        self.assertIsNone(self.check("Passed Senate with an amendment.", day="2025-01-01"))
        self.assertIsNone(amended_since_summary("Introduced in House", None, None))


def _test_database_available():
    if not os.environ.get("DATABASE_URL", "").endswith("_test"):
        return False
    try:
        with engine.connect():
            return True
    except Exception:
        return False


@unittest.skipUnless(_test_database_available(), "needs a reachable *_test Postgres database")
class SyncSummariesTests(unittest.TestCase):
    CONGRESS = 997

    def setUp(self):
        from init_db import ensure_schema

        ensure_schema()
        self._cleanup()
        self.addCleanup(self._cleanup)
        with SessionLocal() as session:
            session.add_all([Bill(id=f"997-hr-{n}", title="Test", summary="Old.") for n in (1, 2)])
            session.commit()

    def _cleanup(self):
        with SessionLocal() as session:
            session.query(Bill).filter(Bill.id.like("997-%")).delete(synchronize_session=False)
            session.commit()

    def _sync(self, *pages, **kwargs):
        """Run against these feed pages; returns (stats, params of the first request)."""
        calls = []

        def get(url, params=None):
            calls.append((params, engine.pool.checkedout()))
            more = len(calls) < len(pages)
            return {"summaries": pages[len(calls) - 1], "pagination": {"next": "next" if more else None}}

        with patch.object(bill_summaries, "congress_get", side_effect=get):
            stats = sync_summaries(self.CONGRESS, log=lambda _m: None, **kwargs)
        self.assertEqual({open_ for _params, open_ in calls} - {0}, set(), "a transaction was open during a request")
        return stats, calls[0][0] if calls else None

    def test_reads_everything_once_then_resumes(self):
        stats, params = self._sync(
            [INTRODUCED, item("Introduced in House", "2025-05-01", "Two.", "2026-01-05T00:00:00Z", number="2")],
            [{**PASSED, "updateDate": "2026-03-01T00:00:00Z"}, item("Passed House", "2026-01-01", "x", number="9")],
        )
        self.assertEqual((stats["read"], stats["bills"], stats["changed"]), (4, 2, 2))
        self.assertEqual(params["fromDateTime"], "3781-01-01T00:00:00Z")
        with SessionLocal() as session:
            bill = session.get(Bill, "997-hr-1")
            self.assertEqual((bill.summary, bill.introduced_summary), (PASSED["text"], INTRODUCED["text"]))
            self.assertEqual(bill.summary_feed_at, datetime(2026, 3, 1))

        stats, params = self._sync([{**PASSED, "updateDate": "2026-03-01T00:00:00Z"}])
        self.assertEqual((stats["bills"], stats["changed"]), (1, 0))
        self.assertEqual(params["fromDateTime"], "2026-02-27T00:00:00Z")
        self.assertEqual(self._sync([], full=True)[1]["fromDateTime"], "3781-01-01T00:00:00Z")

    def test_a_congress_with_no_stored_bills_is_skipped(self):
        self._cleanup()
        stats, params = self._sync([INTRODUCED])
        self.assertIsNone(params)
        self.assertEqual(stats["read"], 0)


if __name__ == "__main__":
    unittest.main()
