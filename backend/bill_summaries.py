"""Keep each bill's CRS summary on the newest version Congress.gov has.

CRS writes a summary when a bill is introduced and may write another each time
the text changes (reported, passed, became law), sometimes many months later.
`congress_client.py enrich` only fills a missing summary, so this step reads
Congress.gov's feed of every summary written or edited since the last run and
moves stored bills to the newest version. A changed summary makes the bill due
for the classifier (services/bill_classification.py input_hash).

When a bill has moved past its introduced version, that first summary is kept
in bills.introduced_summary, so the TLDR and ELI5 can say what was added or
replaced along the way.

Usage:
    python congress_client.py summaries [--congress 119] [--full]
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from congress_client import (
    BASE_URL,
    CURRENT_CONGRESS,
    PAGE_SIZE,
    congress_get,
    make_bill_id,
    parse_congress_date,
)
from database import SessionLocal
from init_db import ensure_schema
from models import Bill
from services.bill_effects import plain_summary
from services.bill_versions import is_introduced

# Re-read this much before the newest summary seen, in case the feed adds one
# slightly out of order.
OVERLAP = timedelta(days=2)
# Bills saved per transaction, so other jobs never wait long on a row.
COMMIT_EVERY = 100
_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def _text(item: dict) -> str:
    text = item.get("text")
    return text.strip() if isinstance(text, str) else ""


def _order(item: dict) -> tuple:
    # By the date of the action it describes, not updateDate: CRS also edits
    # old versions. Introduced comes first when a bill is reported that day.
    return (
        item.get("actionDate") or "",
        not is_introduced(item.get("actionDesc")),
        item.get("updateDate") or "",
    )


def latest_version(summaries: list[dict] | None) -> dict | None:
    """The summary of the bill's newest version, ignoring empty ones."""
    return max((s for s in summaries or [] if _text(s)), key=_order, default=None)


def same_words(a: str | None, b: str | None) -> bool:
    """Whether two summaries say the same thing apart from markup."""
    def words(value):
        return re.sub(r"\W+", " ", plain_summary(value)).strip().lower()

    return words(a) == words(b)


def apply_summaries(bill: Bill, summaries: list[dict]) -> bool:
    """Move a bill to the newest of these versions. Returns whether its
    summary text changed.

    summaries may be all of a bill's versions or only recently edited ones, so
    one older than the stored version never replaces it. A bill stored before
    versions were recorded takes whatever is newest here.
    """
    before = bill.summary
    latest = latest_version(summaries)
    if latest is None:
        return False
    version, version_date = latest.get("actionDesc"), parse_congress_date(latest.get("actionDate"))
    introduced = latest_version([s for s in summaries if is_introduced(s.get("actionDesc"))])
    introduced_text = _text(introduced) if introduced else bill.introduced_summary

    stored = {
        "actionDesc": bill.summary_version,
        "actionDate": bill.summary_version_date.isoformat() if bill.summary_version_date else "",
    }
    newer = (
        bill.summary_version is None
        or version == bill.summary_version
        or _order({**latest, "updateDate": ""}) >= _order(stored)
    )
    if newer:
        if introduced is None and is_introduced(bill.summary_version) and not is_introduced(version):
            introduced_text = bill.summary
        # Markup alone is not worth another classification.
        if not same_words(bill.summary, _text(latest)):
            bill.summary = _text(latest)
        bill.summary_version = version
        bill.summary_version_date = version_date

    moved_on = bool(introduced_text) and not is_introduced(bill.summary_version)
    bill.introduced_summary = (
        introduced_text if moved_on and not same_words(introduced_text, bill.summary) else None
    )
    return bill.summary != before


def fetch_updated_summaries(congress: int, since: datetime | None) -> list[dict]:
    """Every summary in this Congress updated since then (None: all of them)."""
    # Without dates the feed only covers the last day.
    start = since or datetime(1789 + 2 * (congress - 1), 1, 1)
    url = f"{BASE_URL}/summaries/{congress}"
    params = {
        "fromDateTime": start.strftime(_FORMAT),
        "toDateTime": (datetime.now(timezone.utc) + timedelta(days=1)).strftime(_FORMAT),
        "sort": "updateDate asc",
        "limit": PAGE_SIZE,
        "format": "json",
    }
    items: list[dict] = []
    while url:
        payload = congress_get(url, params=params)
        items.extend(payload.get("summaries") or [])
        url = (payload.get("pagination") or {}).get("next")
        params = None
    return items


def _updated_at(item: dict) -> datetime | None:
    try:
        return datetime.strptime(item.get("updateDate") or "", _FORMAT)
    except ValueError:
        return None


def sync_summaries(congress: int = CURRENT_CONGRESS, *, full: bool = False, log=print) -> dict:
    """Apply the feed to stored bills. The first run (or full) reads the whole
    Congress; later ones resume from the newest summary already applied."""
    ensure_schema()
    # Bills stay loaded after a commit, and no transaction is open during the
    # Congress.gov requests.
    session = SessionLocal(expire_on_commit=False)
    stats = {"read": 0, "bills": 0, "changed": 0, "changed_bills": []}
    try:
        if session.query(Bill.id).filter(Bill.id.like(f"{congress}-%")).first() is None:
            return stats
        newest = session.query(func.max(Bill.summary_feed_at)).filter(Bill.id.like(f"{congress}-%")).scalar()
        session.commit()
        items = fetch_updated_summaries(congress, None if full or newest is None else newest - OVERLAP)
        stats["read"] = len(items)

        by_bill: dict[str, list[dict]] = defaultdict(list)
        for item in items:
            ref = item.get("bill") or {}
            if ref.get("type") and ref.get("number"):
                by_bill[make_bill_id(ref.get("congress") or congress, ref["type"], ref["number"])].append(item)
        # Oldest update first, so a run that stops partway resumes there.
        seen = {
            bill_id: max((u for s in rows if (u := _updated_at(s))), default=datetime.min)
            for bill_id, rows in by_bill.items()
        }
        ordered = sorted(by_bill, key=seen.__getitem__)
        for start in range(0, len(ordered), COMMIT_EVERY):
            batch = ordered[start:start + COMMIT_EVERY]
            for bill in session.query(Bill).filter(Bill.id.in_(batch)).order_by(Bill.id):
                stats["bills"] += 1
                if apply_summaries(bill, by_bill[bill.id]):
                    stats["changed"] += 1
                    stats["changed_bills"].append(bill.id)
                    log(f"  {bill.id}: {bill.summary_version}")
                if seen[bill.id] != datetime.min:
                    bill.summary_feed_at = max(seen[bill.id], bill.summary_feed_at or datetime.min)
            session.commit()
            session.expunge_all()
        return stats
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
