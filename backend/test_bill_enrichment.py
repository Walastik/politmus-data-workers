import os
import unittest
from datetime import date, datetime, timedelta
from unittest.mock import MagicMock, patch

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/politmus_test",
)

import requests

import congress_client
from database import SessionLocal, engine
from models import Bill, FeedEvent, RollCall, Vote, Official

NOW = datetime(2026, 12, 24, 12, 0)


def _http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(str(status), response=response)


def _test_database_available():
    if not os.environ.get("DATABASE_URL", "").endswith("_test"):
        return False
    try:
        with engine.connect():
            return True
    except Exception:
        return False


@unittest.skipUnless(_test_database_available(), "needs a reachable *_test Postgres database")
class EnrichmentTests(unittest.TestCase):
    # Congress 998 keeps seeded bills apart from real ones.
    PREFIX = "998-"

    def setUp(self):
        from init_db import ensure_schema

        ensure_schema()
        self._cleanup()
        self.addCleanup(self._cleanup)
        real_query = congress_client.enrichment_due_query
        for patcher in (
            patch("congress_client._require_api_key"),
            patch("congress_client._utc_now_naive", return_value=NOW),
            patch("congress_client.refresh_bill_velocity", return_value={
                "bills_scored": 0, "days_to_vote_set": 0, "velocity_buckets_set": 0,
                "mean": None, "std": None,
            }),
            # Leave any other bills in the test database alone.
            patch("congress_client.enrichment_due_query", side_effect=lambda session, now: (
                real_query(session, now).filter(Bill.id.like(f"{self.PREFIX}%"))
            )),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _cleanup(self):
        with SessionLocal() as session:
            like = f"{self.PREFIX}%"
            session.query(FeedEvent).filter(FeedEvent.bill_id.like(like)).delete()
            ids = [r.id for r in session.query(RollCall).filter(RollCall.bill_id.like(like))]
            session.query(Vote).filter(Vote.roll_call_id.in_(ids)).delete()
            session.query(RollCall).filter(RollCall.id.in_(ids)).delete()
            session.query(Bill).filter(Bill.id.like(like)).delete()
            session.query(Official).filter(Official.id == "TEST-ENRICH").delete()
            session.commit()

    def _add(self, number, **fields):
        """A bill missing only its summary, unless `fields` says otherwise."""
        values = dict(
            id=f"{self.PREFIX}hr-{number}", title="Test", policy_area="Health",
            introduced_date=date(2026, 12, 1), sponsor_party="Democratic",
            cosponsor_party_breakdown={}, bipartisan_type="single_party",
            status="Introduced", latest_action_text="Referred",
            latest_action_date=date(2026, 12, 1), level="federal",
        )
        values.update(fields)
        with SessionLocal() as session:
            session.add(Bill(**values))
            session.commit()
        return values["id"]

    def _checked_at(self, bill_id):
        with SessionLocal() as session:
            return session.get(Bill, bill_id).enrichment_checked_at

    def _due(self):
        with SessionLocal() as session:
            return [b.id for b in congress_client.enrichment_due_query(session, NOW)]

    def test_recently_checked_bills_wait_and_new_ones_go_first(self):
        stale = self._add(1, enrichment_checked_at=NOW - timedelta(days=4))
        self._add(2, enrichment_checked_at=NOW - timedelta(days=1))
        older = self._add(3)
        newer = self._add(4, latest_action_date=date(2026, 12, 20))
        self.assertEqual(self._due(), [newer, older, stale])

    def test_a_bill_missing_its_vote_date_does_not_wait(self):
        bill_id = self._add(1, summary="Done", enrichment_checked_at=NOW - timedelta(hours=1))
        self.assertEqual(self._due(), [])
        with SessionLocal() as session:
            session.add(Official(id="TEST-ENRICH", name="Test, Ada"))
            roll_call = RollCall(
                bill_id=bill_id, chamber="House", source_roll_call_id="998-house-1-1",
            )
            session.add(roll_call)
            session.flush()
            session.add(Vote(roll_call_id=roll_call.id, official_id="TEST-ENRICH", position="Yea"))
            session.commit()
        self.assertEqual(self._due(), [bill_id])

    def test_no_transaction_is_open_during_requests(self):
        for number in (1, 2, 3):
            self._add(number)
        open_transactions = []

        def summaries(*_args):
            open_transactions.append(engine.pool.checkedout())
            return []

        with patch("congress_client.fetch_bill_summaries", side_effect=summaries):
            stats = congress_client.sync_bill_enrichment()
        self.assertEqual(open_transactions, [0, 0, 0])
        self.assertEqual(stats["bills_unchanged"], 3)
        self.assertEqual(self._due(), [])

    def test_failed_lookups_are_retried_next_run_but_404s_wait(self):
        missing = self._add(1)
        down = self._add(2)

        def summaries(_congress, _type, number):
            raise _http_error(404 if number == "1" else 503)

        with patch("congress_client.fetch_bill_summaries", side_effect=summaries):
            congress_client.sync_bill_enrichment()
        self.assertEqual(self._checked_at(missing), NOW)
        self.assertIsNone(self._checked_at(down))

    def test_a_failed_cosponsor_lookup_is_retried_next_run(self):
        bill_id = self._add(1, summary="Done", cosponsor_party_breakdown=None)
        with patch("congress_client.fetch_bill_detail", return_value={}), patch(
            "congress_client.fetch_bill_cosponsors", side_effect=requests.ConnectionError("down")
        ):
            congress_client.sync_bill_enrichment()
        self.assertIsNone(self._checked_at(bill_id))

    def test_summary_is_saved(self):
        bill_id = self._add(1)
        with patch("congress_client.fetch_bill_summaries", return_value=[
            {"updateDate": "2026-12-20", "text": "Funds clinics."}
        ]):
            stats = congress_client.sync_bill_enrichment()
        self.assertEqual(stats["summaries_set"], 1)
        with SessionLocal() as session:
            self.assertEqual(session.get(Bill, bill_id).summary, "Funds clinics.")

    def test_stops_at_the_time_limit(self):
        for number in (1, 2, 3):
            self._add(number)
        clock = [0.0]

        def summaries(*_args):
            clock[0] += 40 * 60
            return []

        with patch("congress_client.time") as fake_time, patch(
            "congress_client.fetch_bill_summaries", side_effect=summaries
        ):
            fake_time.monotonic.side_effect = lambda: clock[0]
            stats = congress_client.sync_bill_enrichment(max_minutes=60)
        self.assertEqual(stats["bills_left"], 1)
        self.assertEqual(len(self._due()), 1)


class RecentBillsNotFoundTests(unittest.TestCase):
    ITEMS = [
        {"congress": 119, "type": "HR", "number": "1"},
        {"congress": 119, "type": "HR", "number": "2"},
    ]

    def _sync(self, detail):
        with patch("congress_client._require_api_key"), patch(
            "congress_client.ensure_schema"
        ), patch("congress_client.SessionLocal", return_value=MagicMock()), patch(
            "congress_client.load_official_ids", return_value=set()
        ), patch("congress_client.fetch_recent_bills", return_value=self.ITEMS), patch(
            "congress_client.fetch_bill_detail", side_effect=detail
        ), patch("congress_client.fetch_bill_cosponsors", return_value=[]), patch(
            "congress_client.upsert_bill"
        ) as upsert:
            stats = congress_client.sync_recent_bills(sync_votes=False)
        return stats, upsert

    def test_404_skips_only_that_bill(self):
        stats, upsert = self._sync([_http_error(404), {"title": "Second"}])
        self.assertEqual((stats["bills_not_found"], stats["bills_upserted"]), (1, 1))
        self.assertEqual(upsert.call_args.args[1], "119-hr-2")

    def test_other_errors_still_stop_the_run(self):
        with self.assertRaises(requests.HTTPError):
            self._sync([_http_error(403)])


if __name__ == "__main__":
    unittest.main()
