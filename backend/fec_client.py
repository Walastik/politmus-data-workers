"""Campaign finance for federal officials from the OpenFEC API.

crosswalk: load bioguide -> FEC candidate IDs (and OpenSecrets IDs) and the
    top leadership posts (services/leadership.py) from
    unitedstates/congress-legislators onto officials.
totals: fetch per-election totals for each current member, plus donation-size
    and donor-state breakdowns for their most recent elections.
pacs: fetch every itemized PAC gift (Form 3 line 11C) for those elections.
    Needs `totals` first; time-boxed and resumable.
candidates: load everyone running for the House or Senate in a cycle into
    candidacies, linking sitting members and adding level='candidate'
    officials for everyone else.

`totals` and `pacs` work through a queue of current members (default),
this cycle's candidacies (--candidates) or both (--all). Only targets with
something new are due: a candidacy whose coverage date (refreshed daily by
`candidates`) moved or whose outside spending is stale, and a member not on
this cycle's ballot once a week. --max-requests caps a run's OpenFEC calls so
several short runs a day share the key's 1,000 requests an hour.
"""

from dataclasses import dataclass

import argparse
import os
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlparse

import requests

from api.filters import STATE_ABBR_BY_NAME, STATE_NAME_BY_ABBR
from config import FEC_API_KEY
from congress_client import INITIAL_BACKOFF_SECONDS, MAX_RETRIES, _retry_wait_seconds
from database import SessionLocal
from init_db import ensure_schema
from key_redaction import safe_request_error
from sqlalchemy import func

from models import Candidacy, Official, OfficialFinanceTotal, PacContribution, PacContributionSync
from services.candidate_races import (
    CANDIDATE_DETAIL_MIN_RECEIPTS, CANDIDATE_LEVEL, current_cycle, general_election_date,
)
from services import ballot_nominees, leadership
from services.finance_insights import election_periods, is_completed, pac_category

BASE_URL = "https://api.open.fec.gov/v1"
CROSSWALK_URL = (
    "https://unitedstates.github.io/congress-legislators/legislators-current.json"
)
API_KEY = FEC_API_KEY or "DEMO_KEY"
# api.data.gov keys allow 1,000 requests an hour; 3.6s keeps a run under that.
REQUEST_PAUSE_SECONDS = float(os.getenv("FEC_REQUEST_PAUSE_SECONDS", "3.6"))
RATE_LIMIT_BACKOFF_SECONDS = 120.0
# A key that is out of requests gets Retry-After in hours; stop instead of sleeping.
MAX_RATE_LIMIT_WAIT_SECONDS = 600.0
# Size and state breakdowns cost two extra calls each, so only the latest
# elections get them (the one in progress and the last one decided).
BREAKDOWN_ELECTIONS = 2
TOP_STATES = 5
TOP_OUTSIDE_SPENDERS = 5
# A two-year period of PAC gifts is a few hundred rows; the cap only guards
# against a pagination loop.
PAC_MAX_PAGES = 100
# FEC processes itemized receipts weeks after a report's totals appear. Until
# the gifts reach within PAC_CAUGHT_UP_DAYS of the coverage date, the current
# period re-fetches each run, for at most PAC_PROCESSING_DAYS.
PAC_CAUGHT_UP_DAYS = 30
PAC_PROCESSING_DAYS = 90
# Outside groups spend most in a race's final weeks, so candidates on the
# general-election ballot refresh it every couple of days then; otherwise weekly.
OUTSIDE_SPENDING_FINAL_DAYS = 60
OUTSIDE_SPENDING_FINAL_REFRESH_DAYS = 2
OUTSIDE_SPENDING_REFRESH_DAYS = 7
# Members not running this cycle have no daily coverage date to watch; they
# file twice a year, so a weekly look is plenty.
MEMBER_REFRESH_DAYS = 7
# A run stops starting new targets when fewer requests than this are left,
# so the last one is not cut off halfway.
TARGET_REQUEST_RESERVE = 10
# Campaign committees whose Schedule A holds the candidate's receipts.
CAMPAIGN_COMMITTEE_DESIGNATIONS = {"P", "A"}
# by_candidate aggregates one row per spender and side; a big race can need
# a few pages.
OUTSIDE_SPENDING_MAX_PAGES = 5
# Itemized Schedule E is one row per expenditure; the costliest Senate races
# run to a few thousand.
OUTSIDE_ITEMIZED_MAX_PAGES = 40
# FEC ID prefix -> years in the election period spending is reported against.
ELECTION_PERIOD_YEARS = {"H": 2, "P": 4, "S": 6}

CANDIDATE_OFFICES = {"S": "Senate candidate", "H": "House candidate"}
# FEC party code -> the full name Congress.gov uses on officials.
FEC_PARTIES = {
    "DEM": "Democratic",
    "DFL": "Democratic",
    "REP": "Republican",
    "IND": "Independent",
    "NPA": "Independent",
    "NNE": "Independent",
    "UN": "Independent",
    "LIB": "Libertarian",
    "GRE": "Green",
    "CON": "Constitution",
}
# Form 1 websites on these hosts are profiles or donation pages, not a site
# with an issues page to read.
NON_CAMPAIGN_HOSTS = (
    "facebook.com", "instagram.com", "twitter.com", "x.com", "linktr.ee",
    "youtube.com", "tiktok.com", "linkedin.com", "actblue.com", "winred.com",
    "anedot.com", "secure.ngpvan.com",
)
NAME_PREFIXES = {"MR", "MRS", "MS", "MISS", "DR", "HON", "REV", "SEN", "REP", "GEN", "COL"}
NAME_SUFFIXES = {"JR": "Jr.", "SR": "Sr.", "II": "II", "III": "III", "IV": "IV", "V": "V", "MD": "M.D.", "PHD": "Ph.D."}

# FEC column -> OfficialFinanceTotal column.
TOTALS_FIELDS = {
    "receipts": "receipts",
    "contributions": "contributions",
    "individual_contributions": "individual_contributions",
    "individual_itemized_contributions": "individual_itemized",
    "individual_unitemized_contributions": "individual_unitemized",
    "other_political_committee_contributions": "pac_contributions",
    "political_party_committee_contributions": "party_contributions",
    "candidate_contribution": "candidate_contributions",
    "loans_made_by_candidate": "candidate_loans",
    "transfers_from_other_authorized_committee": "joint_fundraising_transfers",
    "disbursements": "disbursements",
    "last_cash_on_hand_end_period": "cash_on_hand",
    "last_debts_owed_by_committee": "debts",
}


class RateLimited(RuntimeError):
    """OpenFEC asked us to wait longer than MAX_RATE_LIMIT_WAIT_SECONDS."""


class BudgetSpent(RuntimeError):
    """This run's --max-requests are used up."""


_request_budget = {"used": 0, "limit": None}


def set_request_budget(limit):
    _request_budget.update(used=0, limit=limit)


def requests_left():
    limit = _request_budget["limit"]
    return None if limit is None else limit - _request_budget["used"]


def fec_get(path, params=None):
    """GET JSON from OpenFEC with pacing and 429/5xx backoff."""
    url = BASE_URL + path
    # Header only (api.data.gov accepts X-Api-Key): a key in the query string
    # ends up in error messages.
    headers = {"X-Api-Key": API_KEY}
    query = dict(params or {})

    delay = INITIAL_BACKOFF_SECONDS
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        if requests_left() is not None and requests_left() <= 0:
            raise BudgetSpent(f"Request budget of {_request_budget['limit']} used")
        _request_budget["used"] += 1
        time.sleep(REQUEST_PAUSE_SECONDS)
        try:
            response = requests.get(url, headers=headers, params=query, timeout=30)
        except requests.RequestException as exc:
            last_error = safe_request_error(exc)
            print(f"  Request error ({last_error}); retrying in {delay:.1f}s...")
            time.sleep(delay)
            delay *= 2
            continue

        if response.status_code == 429 or response.status_code >= 500:
            # api.data.gov blocks an over-limit key for up to an hour, so a
            # 429 waits minutes rather than seconds.
            if response.status_code == 429:
                fallback = RATE_LIMIT_BACKOFF_SECONDS * attempt
            else:
                fallback = delay
            wait = _retry_wait_seconds(response, fallback)
            if wait > MAX_RATE_LIMIT_WAIT_SECONDS:
                raise RateLimited(
                    f"OpenFEC rate limit reached; Retry-After is {wait / 60:.0f} minutes"
                )
            print(
                f"  HTTP {response.status_code} from OpenFEC; "
                f"retrying in {wait:.1f}s (attempt {attempt}/{MAX_RETRIES})..."
            )
            time.sleep(wait)
            delay *= 2
            last_error = requests.HTTPError(
                f"{response.status_code} for {url}", response=response
            )
            continue

        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            raise safe_request_error(exc) from None
        return response.json()

    if last_error:
        raise last_error


def crosswalk_ids(legislators):
    """Map bioguide -> (FEC candidate IDs, OpenSecrets ID) from congress-legislators."""
    ids_by_bioguide = {}
    for legislator in legislators:
        ids = legislator.get("id") or {}
        bioguide = ids.get("bioguide")
        if not bioguide:
            continue
        ids_by_bioguide[bioguide] = (list(ids.get("fec") or []), ids.get("opensecrets"))
    return ids_by_bioguide


def apply_crosswalk(session, legislators, today=None, log=print):
    """Load FEC and OpenSecrets IDs and the top leadership posts onto officials."""
    ids_by_bioguide = crosswalk_ids(legislators)
    posts = {
        (legislator.get("id") or {}).get("bioguide"): leadership.legislators_post(legislator, today)
        for legislator in legislators
    }
    stats = {"legislators": len(ids_by_bioguide), "updated": 0, "not_in_officials": 0}
    for bioguide, (fec_ids, opensecrets_id) in ids_by_bioguide.items():
        official = session.get(Official, bioguide)
        if official is None:
            stats["not_in_officials"] += 1
            continue
        official.fec_candidate_ids = fec_ids or None
        official.opensecrets_id = opensecrets_id
        official.legislators_leadership = posts.get(bioguide)
        stats["updated"] += 1
    # Someone who left Congress drops out of legislators-current.
    for official in session.query(Official).filter(Official.legislators_leadership.isnot(None)):
        if official.id not in ids_by_bioguide:
            official.legislators_leadership = None
    leadership.refresh(session, log=log)
    return stats


def run_crosswalk():
    ensure_schema()
    response = requests.get(CROSSWALK_URL, timeout=60)
    response.raise_for_status()
    session = SessionLocal()
    try:
        stats = apply_crosswalk(session, response.json())
        session.commit()
    finally:
        session.close()
    print(
        f"Crosswalk: {stats['updated']} officials updated from "
        f"{stats['legislators']} legislators "
        f"({stats['not_in_officials']} not in officials)."
    )
    return stats


def fec_ids_for_office(fec_ids, office):
    """Candidate IDs for the seat the official holds now.

    FEC IDs start with the office sought: S (Senate), H (House, including
    delegates and the resident commissioner) or P (President).
    """
    office = (office or "").strip().lower()
    prefix = "S" if office in ("senator", CANDIDATE_OFFICES["S"].lower()) else "H"
    return [fec_id for fec_id in fec_ids or [] if fec_id.upper().startswith(prefix)]


def _money(value):
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _date(value):
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])


def totals_values(result):
    """OfficialFinanceTotal column values from one /candidate/{id}/totals/ row."""
    values = {column: _money(result.get(field)) for field, column in TOTALS_FIELDS.items()}
    values["coverage_start_date"] = _date(result.get("coverage_start_date"))
    values["coverage_end_date"] = _date(result.get("coverage_end_date"))
    return values


def size_breakdown(results):
    return sorted(
        (
            {
                "size": row["size"],
                "total": float(row.get("total") or 0),
                "count": row.get("count"),
            }
            for row in results
            if row.get("size") is not None
        ),
        key=lambda row: row["size"],
    )


def state_breakdown(results, home_state):
    """In-state vs. out-of-state itemized giving, plus the top donor states."""
    rows = [
        {
            "state": row.get("state"),
            "total": float(row.get("total") or 0),
            "count": row.get("count"),
        }
        for row in results
        if row.get("state")
    ]
    total = sum(row["total"] for row in rows)
    in_state = None
    out_of_state = None
    if home_state:
        in_state = sum(row["total"] for row in rows if row["state"] == home_state)
        out_of_state = total - in_state
    rows.sort(key=lambda row: row["total"], reverse=True)
    return {
        "home_state": home_state,
        "in_state": in_state,
        "out_of_state": out_of_state,
        "total": total,
        "top_states": rows[:TOP_STATES],
    }


def _home_state_abbr(state):
    if not state:
        return None
    state = state.strip()
    if len(state) == 2:
        return state.upper()
    return STATE_ABBR_BY_NAME.get(state.lower())


def fetch_totals(fec_id):
    payload = fec_get(
        f"/candidate/{fec_id}/totals/",
        params={"election_full": "true", "per_page": 100, "sort": "-candidate_election_year"},
    )
    return [row for row in payload.get("results") or [] if row.get("candidate_election_year")]


def fetch_breakdowns(fec_id, election_year, home_state):
    params = {
        "candidate_id": fec_id,
        "cycle": election_year,
        "election_full": "true",
        "per_page": 100,
    }
    sizes = fec_get("/schedules/schedule_a/by_size/by_candidate/", params=params)
    states = fec_get("/schedules/schedule_a/by_state/by_candidate/", params=params)
    return (
        size_breakdown(sizes.get("results") or []),
        state_breakdown(states.get("results") or [], home_state),
    )


def outside_spending_summary(results):
    """Support/oppose totals and top spenders from Schedule E by_candidate rows."""
    sides = {"S": {}, "O": {}}
    for row in results:
        side = sides.get(row.get("support_oppose_indicator"))
        if side is None:
            continue
        key = row.get("committee_id") or row.get("committee_name")
        spender = side.setdefault(
            key,
            {"committee_id": row.get("committee_id"), "name": row.get("committee_name"), "total": 0.0},
        )
        spender["total"] += float(row.get("total") or 0)

    summary = {}
    for code, name in (("S", "support"), ("O", "oppose")):
        spenders = sorted(sides[code].values(), key=lambda s: s["total"], reverse=True)
        for spender in spenders:
            spender["total"] = round(spender["total"], 2)
        summary[f"{name}_total"] = round(sum(s["total"] for s in spenders), 2)
        summary[f"{name}_count"] = len(spenders)
        summary[f"top_{name}"] = spenders[:TOP_OUTSIDE_SPENDERS]
    return summary


def fetch_outside_spending(fec_id, election_year, today=None):
    """Support/oppose summary for one candidate's election.

    A finished election uses FEC's by_candidate totals, which are complete
    by then. A race still under way can't: those totals only count reports
    FEC has finished processing, months behind, so they miss most of the
    spending in a race's final stretch. It adds up the itemized expenditures
    instead, from processed data and from filings not yet processed.
    """
    if is_completed(election_year, today):
        return outside_spending_summary(fetch_outside_spending_totals(fec_id, election_year))
    start = election_period_start(fec_id, election_year)
    processed = fetch_processed_expenditures(fec_id, election_year, start)
    efiled = fetch_efiled_expenditures(fec_id)
    return outside_spending_summary(merge_expenditures(processed, efiled, start))


def election_period_start(fec_id, election_year):
    """First day of the period an election's spending is reported against:
    two years for the House, four for president and six for the Senate."""
    years = ELECTION_PERIOD_YEARS.get(fec_id[:1], 2)
    return date(election_year - years + 1, 1, 1)


def fetch_processed_expenditures(fec_id, election_year, start):
    """Itemized Schedule E rows FEC has processed, for every two-year period
    of the election. Biggest first, so a capped race only loses the smallest."""
    params = {
        "candidate_id": fec_id,
        "cycle": list(range(start.year + start.year % 2, election_year + 1, 2)),
        "per_page": 100,
        "sort": "-expenditure_amount",
    }
    results = []
    for _ in range(OUTSIDE_ITEMIZED_MAX_PAGES):
        payload = fec_get("/schedules/schedule_e/", params=params)
        rows = payload.get("results") or []
        results.extend(rows)
        last_indexes = (payload.get("pagination") or {}).get("last_indexes")
        if not rows or not last_indexes:
            break
        params = {**params, **last_indexes}
    return results


def fetch_efiled_expenditures(fec_id):
    """Schedule E rows from filings as they arrive, before FEC processes them.
    FEC keeps only the last few months of these."""
    results = []
    for page in range(1, OUTSIDE_ITEMIZED_MAX_PAGES + 1):
        payload = fec_get(
            "/schedules/schedule_e/efile/",
            params={
                "candidate_id": fec_id,
                "per_page": 100,
                "page": page,
                "sort": "-expenditure_amount",
            },
        )
        results.extend(payload.get("results") or [])
        pages = (payload.get("pagination") or {}).get("pages") or 1
        if page >= pages:
            break
    return results


def _row_date(row):
    value = row.get("dissemination_date") or row.get("expenditure_date")
    return value[:10] if value else None


def merge_expenditures(processed, efiled, start):
    """One row per expenditure, in the by_candidate shape the summary reads.

    The same spending can be reported up to four times: in a 24- or 48-hour
    notice, again in the group's next regular report, in either feed, and in
    amendments to any of those. Kept: the latest version of each filing,
    each transaction once, and a notice only when it falls after the latest
    regular report that would repeat it. Memo lines repeat other entries.
    """
    superseded = set()
    coverage_end = {}
    for row in efiled:
        filing = row.get("filing") or {}
        latest = filing.get("most_recent_filing")
        for number in filing.get("amendment_chain") or []:
            if latest and number != latest:
                superseded.add(number)
        if filing.get("coverage_end_date"):
            coverage_end[row.get("file_number")] = filing["coverage_end_date"][:10]

    start = start.isoformat()
    items = {}
    for row in [*processed, *efiled]:
        if row.get("most_recent") is False or row.get("memo_code") == "X":
            continue
        if row.get("file_number") in superseded:
            continue
        if row.get("support_oppose_indicator") not in ("S", "O"):
            continue
        day = _row_date(row)
        if day and day < start:
            continue
        key = (row.get("committee_id"), row.get("file_number"), row.get("transaction_id"))
        items.setdefault(key, row)

    # Latest date each group's regular reports reach; a notice up to then is
    # already counted in one of them.
    reported_through = {}
    for (committee_id, file_number, _), row in items.items():
        if row.get("is_notice"):
            continue
        through = coverage_end.get(file_number) or _row_date(row)
        if through and through > reported_through.get(committee_id, ""):
            reported_through[committee_id] = through

    merged = []
    for (committee_id, _, _), row in items.items():
        day = _row_date(row)
        if row.get("is_notice") and day and day <= reported_through.get(committee_id, ""):
            continue
        merged.append({
            "committee_id": committee_id,
            "committee_name": (row.get("committee") or {}).get("name") or row.get("committee_name"),
            "support_oppose_indicator": row["support_oppose_indicator"],
            "total": row.get("expenditure_amount") or 0,
        })
    return merged


def fetch_outside_spending_totals(fec_id, election_year):
    results = []
    for page in range(1, OUTSIDE_SPENDING_MAX_PAGES + 1):
        payload = fec_get(
            "/schedules/schedule_e/by_candidate/",
            params={
                "candidate_id": fec_id,
                "cycle": election_year,
                "election_full": "true",
                "per_page": 100,
                "page": page,
            },
        )
        results.extend(payload.get("results") or [])
        pages = (payload.get("pagination") or {}).get("pages") or 1
        if page >= pages:
            break
    return results


def outside_spending_due(row, today=None):
    """Groups can spend any time, so a race still under way refreshes every run;
    a finished one is fetched once."""
    if row.outside_spending is None:
        return True
    return not is_completed(row.election_year, today)


def sync_official_finance(session, official, today=None, fec_ids=None):
    """Upsert totals for one official; refresh breakdowns that are out of date.

    fec_ids defaults to the IDs for the seat the official holds; a member
    running for another seat passes that race's ID.
    """
    stats = {"elections": 0, "breakdowns": 0, "outside_spending": 0}
    if fec_ids is None:
        fec_ids = fec_ids_for_office(official.fec_candidate_ids, official.office)
    home_state = _home_state_abbr(official.state)
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    rows = []
    for fec_id in fec_ids:
        for result in fetch_totals(fec_id):
            key = (official.id, fec_id, int(result["candidate_election_year"]))
            row = session.get(OfficialFinanceTotal, key)
            if row is None:
                row = OfficialFinanceTotal(
                    official_id=key[0], fec_candidate_id=key[1], election_year=key[2]
                )
                session.add(row)
            for column, value in totals_values(result).items():
                setattr(row, column, value)
            row.fetched_at = now
            rows.append(row)
    stats["elections"] = len(rows)

    rows.sort(key=lambda row: row.election_year, reverse=True)
    for row in rows[:BREAKDOWN_ELECTIONS]:
        if not row.receipts:
            continue
        if outside_spending_due(row, today):
            row.outside_spending = fetch_outside_spending(row.fec_candidate_id, row.election_year, today)
            row.outside_spending_fetched_at = now
            stats["outside_spending"] += 1
        if row.size_breakdown is not None and row.breakdown_coverage_end_date == row.coverage_end_date:
            continue
        row.size_breakdown, row.state_breakdown = fetch_breakdowns(
            row.fec_candidate_id, row.election_year, home_state
        )
        row.breakdown_coverage_end_date = row.coverage_end_date
        stats["breakdowns"] += 1
    return stats


def fetch_committees(fec_id):
    payload = fec_get(f"/candidate/{fec_id}/committees/", params={"per_page": 100})
    return [
        {
            "committee_id": row["committee_id"],
            "designation": row.get("designation"),
            "cycles": row.get("cycles") or [],
            # As registered on Form 1, often bare and upper-case ("KENPAXTON.COM").
            "website": row.get("website"),
        }
        for row in payload.get("results") or []
        if row.get("designation") in CAMPAIGN_COMMITTEE_DESIGNATIONS
    ]


def normalize_website(value):
    """A crawlable https URL from a Form 1 website, or None."""
    value = (value or "").strip().lower()
    if not value or "@" in value or " " in value:
        return None
    if "://" not in value:
        value = "https://" + value
    host = urlparse(value).hostname or ""
    if "." not in host or any(host == h or host.endswith("." + h) for h in NON_CAMPAIGN_HOSTS):
        return None
    return value


def committee_website(committees):
    """The principal campaign committee's website, else an authorized one's."""
    ranked = sorted(committees or [], key=lambda c: c.get("designation") != "P")
    for committee in ranked:
        website = normalize_website(committee.get("website"))
        if website:
            return website
    return None


def refresh_candidate_website(official, fec_id):
    """Take a candidate's campaign site from their FEC committees.

    The committees are cached on the official (the PAC sync reuses them), so
    this costs one request per candidate, once.
    """
    committees = dict(official.fec_committees or {})
    # Lists cached before websites were kept have no "website" key.
    if fec_id not in committees or any("website" not in c for c in committees[fec_id]):
        committees[fec_id] = fetch_committees(fec_id)
        official.fec_committees = committees
    website = committee_website(committees[fec_id])
    if website:
        official.website_url = website
    return website


def committees_for_period(committees, period):
    return [c["committee_id"] for c in committees or [] if period in (c.get("cycles") or [])]


def pac_contribution_values(result):
    """PacContribution columns for one line 11C row; None for memo entries."""
    if (result.get("memo_code") or "").upper() == "X" or not result.get("sub_id"):
        return None
    contributor = result.get("contributor") or {}
    committee_type = contributor.get("committee_type")
    organization_type = contributor.get("organization_type")
    designation = contributor.get("designation")
    return {
        "sub_id": str(result["sub_id"]),
        "contributor_committee_id": result.get("contributor_id") or contributor.get("committee_id"),
        "contributor_name": contributor.get("name") or result.get("contributor_name"),
        "amount": _money(result.get("contribution_receipt_amount")) or Decimal("0.00"),
        "receipt_date": _date(result.get("contribution_receipt_date")),
        "category": pac_category(committee_type, organization_type, designation),
        "committee_type": committee_type,
        "organization_type": organization_type,
        "designation": designation,
        "pdf_url": result.get("pdf_url"),
    }


def fetch_pac_contributions(committee_id, period):
    """Every line 11C row for one committee and period, following FEC's keyset pages."""
    params = {
        "committee_id": committee_id,
        "two_year_transaction_period": period,
        "line_number": "F3-11C",
        "per_page": 100,
        "sort": "contribution_receipt_date",
    }
    results = []
    for _ in range(PAC_MAX_PAGES):
        payload = fec_get("/schedules/schedule_a/", params=params)
        page = payload.get("results") or []
        results.extend(page)
        last_indexes = (payload.get("pagination") or {}).get("last_indexes")
        if len(page) < params["per_page"] or not last_indexes:
            break
        params = {**params, **last_indexes}
    return results


def pac_sync_due(sync, period, coverage_end_date, today=None):
    """A missing period is due. A finished period is re-fetched once if it was
    last fetched while still open. The current one is due when new filings
    arrive, and again each run while FEC is still processing their gifts."""
    if sync is None:
        return True
    today = today or date.today()
    current_period = today.year + (today.year % 2)
    if period < current_period:
        return sync.fetched_at.date() <= date(period, 12, 31)
    if sync.coverage_end_date != coverage_end_date:
        return True
    # Waiting on FEC's processing is a daily check, however often runs come.
    if coverage_end_date is None or sync.fetched_at.date() >= today:
        return False
    caught_up = sync.latest_receipt_date is not None and (
        sync.latest_receipt_date >= coverage_end_date - timedelta(days=PAC_CAUGHT_UP_DAYS)
    )
    return not caught_up and today <= coverage_end_date + timedelta(days=PAC_PROCESSING_DAYS)


def pac_targets(session, official, today=None, fec_ids=None):
    """(fec_id, period, coverage_end_date) for the official's recent elections."""
    if fec_ids is None:
        fec_ids = fec_ids_for_office(official.fec_candidate_ids, official.office)
    rows = (
        session.query(OfficialFinanceTotal)
        .filter(
            OfficialFinanceTotal.official_id == official.id,
            OfficialFinanceTotal.fec_candidate_id.in_(fec_ids or [""]),
            OfficialFinanceTotal.receipts > 0,
        )
        .order_by(OfficialFinanceTotal.election_year.desc())
        .limit(BREAKDOWN_ELECTIONS)
        .all()
    )
    targets = {}
    for row in rows:
        for period in election_periods(row.coverage_start_date, row.election_year, today):
            key = (row.fec_candidate_id, period)
            end = row.coverage_end_date
            if key not in targets or (end and (targets[key] is None or end > targets[key])):
                targets[key] = end
    return [(fec_id, period, end) for (fec_id, period), end in sorted(targets.items())]


def sync_official_pacs(session, official, today=None, fec_ids=None):
    """Fetch the PAC gifts that are due for one official; returns stats."""
    stats = {"periods": 0, "skipped": 0, "gifts": 0}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    targets = pac_targets(session, official, today, fec_ids)
    committees = dict(official.fec_committees or {})
    for fec_id in sorted({fec_id for fec_id, _, _ in targets}):
        if fec_id not in committees:
            committees[fec_id] = fetch_committees(fec_id)
    official.fec_committees = committees

    # Two FEC IDs can share a committee. Fetch each committee and period once,
    # for the ID with the latest coverage (the later ID on a tie).
    owners = {}
    for fec_id, period, coverage_end_date in targets:
        for committee_id in committees_for_period(committees[fec_id], period):
            owner = owners.get((committee_id, period))
            if owner is None or (coverage_end_date or date.min) >= (owner[1] or date.min):
                owners[(committee_id, period)] = (fec_id, coverage_end_date)

    for fec_id, period, coverage_end_date in targets:
        for committee_id in committees_for_period(committees[fec_id], period):
            if owners[(committee_id, period)][0] != fec_id:
                continue
            key = (official.id, committee_id, period)
            sync = session.get(PacContributionSync, key)
            if not pac_sync_due(sync, period, coverage_end_date, today):
                stats["skipped"] += 1
                continue
            values = [
                v for v in map(pac_contribution_values, fetch_pac_contributions(committee_id, period)) if v
            ]
            session.query(PacContribution).filter(
                PacContribution.official_id == official.id,
                PacContribution.committee_id == committee_id,
                PacContribution.two_year_period == period,
            ).delete(synchronize_session=False)
            # sub_id is unique across all of FEC, so a gift stored earlier under
            # another official, committee or period moves to this one.
            sub_ids = sorted({value["sub_id"] for value in values})
            if sub_ids:
                session.query(PacContribution).filter(
                    PacContribution.sub_id.in_(sub_ids)
                ).delete(synchronize_session=False)
            seen = set()
            latest = None
            for value in values:
                if value["sub_id"] in seen:
                    continue
                seen.add(value["sub_id"])
                if value["receipt_date"] and (latest is None or value["receipt_date"] > latest):
                    latest = value["receipt_date"]
                session.add(
                    PacContribution(
                        official_id=official.id,
                        fec_candidate_id=fec_id,
                        committee_id=committee_id,
                        two_year_period=period,
                        **value,
                    )
                )
            if sync is None:
                sync = PacContributionSync(
                    official_id=official.id, committee_id=committee_id, two_year_period=period
                )
                session.add(sync)
            sync.coverage_end_date = coverage_end_date
            sync.latest_receipt_date = latest
            sync.row_count = len(seen)
            sync.fetched_at = now
            stats["periods"] += 1
            stats["gifts"] += len(seen)
            # The session doesn't autoflush, and the deletes above only see flushed gifts.
            session.flush()
    return stats


def _name_case(word):
    """Title-case one word of an all-caps FEC name ("MCCAUL" -> "McCaul")."""
    word = "-".join(part.capitalize() for part in word.lower().split("-"))
    word = "'".join(part[:1].upper() + part[1:] for part in word.split("'"))
    if len(word) > 2 and word.startswith("Mc"):
        word = "Mc" + word[2:].capitalize()
    return word


def parse_fec_name(fec_name):
    """Name parts from FEC's "LAST, FIRST MIDDLE SUFFIX" form.

    Quoted or parenthesized words are nicknames ('CRUZ, RAFAEL EDWARD "TED"');
    honorifics are dropped and suffixes can sit on either side of the comma.
    """
    last, _, rest = (fec_name or "").partition(",")
    parts = {"first_name": None, "middle_name": None, "last_name": None,
             "suffix_name": None, "nickname": None}
    given = []
    for word in rest.replace("(", ' "').replace(")", '" ').split():
        bare = word.strip('".,').upper()
        if not bare:
            continue
        if word.startswith('"') or word.endswith('"'):
            parts["nickname"] = _name_case(bare)
        elif bare in NAME_SUFFIXES:
            parts["suffix_name"] = NAME_SUFFIXES[bare]
        elif bare in NAME_PREFIXES:
            continue
        else:
            given.append(_name_case(bare) + ("." if len(bare) == 1 else ""))
    last_words = []
    for word in last.split():
        bare = word.strip(".,").upper()
        if bare in NAME_SUFFIXES:
            parts["suffix_name"] = NAME_SUFFIXES[bare]
        elif bare not in NAME_PREFIXES:
            last_words.append(_name_case(word.strip(",")))
    parts["last_name"] = " ".join(last_words) or None
    if given:
        parts["first_name"] = given[0]
        parts["middle_name"] = " ".join(given[1:]) or None
    return parts


def fec_party(code, full=None):
    if code and code.upper() in FEC_PARTIES:
        return FEC_PARTIES[code.upper()]
    if full:
        return " ".join(_name_case(word) for word in full.split() if word.upper() != "PARTY") or None
    return None


def candidacy_values(result):
    """Candidacy column values from one /candidates/totals/ row; None if unusable."""
    office = (result.get("office") or "").upper()
    state = (result.get("state") or "").upper()
    if office not in CANDIDATE_OFFICES or not state or not result.get("candidate_id"):
        return None
    district = result.get("district_number")
    return {
        "fec_candidate_id": result["candidate_id"],
        "election_year": int(result.get("candidate_election_year") or result["election_year"]),
        "state": state,
        "office": office,
        "district": int(district) if office == "H" and district is not None else 0,
        "party": fec_party(result.get("party"), result.get("party_full")),
        "incumbent_challenge": result.get("incumbent_challenge"),
        "candidate_status": result.get("candidate_status"),
        "receipts": _money(result.get("receipts")),
        "disbursements": _money(result.get("disbursements")),
        "cash_on_hand": _money(result.get("cash_on_hand_end_period")),
        "coverage_end_date": _date(result.get("coverage_end_date")),
    }


def fetch_candidate_totals(cycle, office, state=None):
    """Every candidate who raised money for one office and cycle, richest first."""
    params = {
        "election_year": cycle,
        "office": office,
        "election_full": "true",
        "is_active_candidate": "true",
        "has_raised_funds": "true",
        "per_page": 100,
        "sort": "-receipts",
    }
    if state:
        params["state"] = state
    results = []
    page = 1
    while True:
        payload = fec_get("/candidates/totals/", params={**params, "page": page})
        results.extend(payload.get("results") or [])
        if page >= ((payload.get("pagination") or {}).get("pages") or 1):
            return results
        page += 1


def fetch_general_election_candidates(cycle):
    """FEC candidate IDs whose campaign filed a pre-general report this cycle.

    Filings name only the committee, so their candidate IDs come from
    /committees/, 100 committees per call.
    """
    committee_ids = set()
    page = 1
    while True:
        payload = fec_get(
            "/filings/",
            params={
                "cycle": cycle,
                "report_type": "12G",
                "form_type": "F3",
                "most_recent": "true",
                "per_page": 100,
                "page": page,
            },
        )
        committee_ids.update(row["committee_id"] for row in payload.get("results") or [] if row.get("committee_id"))
        if page >= ((payload.get("pagination") or {}).get("pages") or 1):
            break
        page += 1
    candidate_ids = set()
    ordered = sorted(committee_ids)
    for start in range(0, len(ordered), 100):
        payload = fec_get(
            "/committees/",
            params={"committee_id": ordered[start:start + 100], "per_page": 100},
        )
        for row in payload.get("results") or []:
            if row.get("designation") in CAMPAIGN_COMMITTEE_DESIGNATIONS:
                candidate_ids.update(row.get("candidate_ids") or [])
    return candidate_ids


def member_ids_by_fec_id(session):
    """FEC candidate ID -> federal official (current or former) holding it."""
    rows = (
        session.query(Official.id, Official.fec_candidate_ids)
        .filter(Official.fec_candidate_ids.isnot(None), Official.level == "federal")
        .order_by(Official.current_member.asc())
        .all()
    )
    # Current members are listed last so they win a shared ID.
    return {fec_id: official_id for official_id, fec_ids in rows for fec_id in fec_ids or []}


def upsert_candidate_official(session, values, fec_name):
    """The level='candidate' official for a non-member, created or refreshed."""
    official = session.get(Official, values["fec_candidate_id"])
    if official is None:
        official = Official(
            id=values["fec_candidate_id"],
            level=CANDIDATE_LEVEL,
            current_member=False,
            fec_candidate_ids=[values["fec_candidate_id"]],
        )
        session.add(official)
    # Wikidata's label beats FEC's legal name once matched.
    if not official.wikidata_id:
        parts = parse_fec_name(fec_name)
        for column, value in parts.items():
            setattr(official, column, value)
        # Show the name they campaign under: "Ted Cruz", not "Rafael Edward Cruz".
        if parts["nickname"]:
            official.first_name = parts["nickname"]
            official.middle_name = None
        official.name = ", ".join(
            part for part in (parts["last_name"], " ".join(
                p for p in (parts["first_name"], parts["middle_name"], parts["suffix_name"]) if p
            )) if part
        ) or fec_name
    official.state = STATE_NAME_BY_ABBR.get(values["state"], values["state"])
    official.party = values["party"]
    official.office = CANDIDATE_OFFICES[values["office"]]
    official.district = values["district"] if values["office"] == "H" else None
    return official


def sync_candidacies(session, results, members=None, now=None):
    """Upsert candidacies from /candidates/totals/ rows; returns stats and seen keys."""
    members = member_ids_by_fec_id(session) if members is None else members
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    stats = {"candidacies": 0, "members": 0, "candidates": 0, "skipped": 0}
    seen = set()
    for result in results:
        values = candidacy_values(result)
        if values is None:
            stats["skipped"] += 1
            continue
        key = (values["fec_candidate_id"], values["election_year"])
        if key in seen:
            continue
        seen.add(key)
        official_id = members.get(values["fec_candidate_id"])
        if official_id:
            stats["members"] += 1
        else:
            official_id = upsert_candidate_official(session, values, result.get("name")).id
            stats["candidates"] += 1
        candidacy = session.get(Candidacy, key)
        if candidacy is None:
            candidacy = Candidacy(fec_candidate_id=key[0], election_year=key[1])
            session.add(candidacy)
        for column, value in values.items():
            setattr(candidacy, column, value)
        candidacy.official_id = official_id
        candidacy.fetched_at = now
        stats["candidacies"] += 1
    session.flush()
    return stats, seen


def run_candidates(cycle=None, offices=None, state=None):
    """Load every House and Senate candidate for the cycle into candidacies."""
    ensure_schema()
    cycle = cycle or current_cycle()
    offices = offices or sorted(CANDIDATE_OFFICES)
    state = state.upper() if state else None
    session = SessionLocal()
    try:
        members = member_ids_by_fec_id(session)
        for office in offices:
            started = datetime.now(timezone.utc).replace(tzinfo=None)
            try:
                results = fetch_candidate_totals(cycle, office, state)
            except RateLimited as exc:
                print(f"{office}: {exc}. Stopping; re-run later.")
                break
            stats, _ = sync_candidacies(session, results, members, now=started)
            # A full sweep drops candidates who stopped filing or withdrew.
            stale = session.query(Candidacy).filter(
                Candidacy.election_year == cycle,
                Candidacy.office == office,
                Candidacy.fetched_at < started,
            )
            if state:
                stale = stale.filter(Candidacy.state == state)
            removed = stale.delete(synchronize_session=False)
            session.commit()
            print(
                f"{cycle} {office}{' ' + state if state else ''}: {stats['candidacies']} candidacies "
                f"({stats['members']} members, {stats['candidates']} candidates), {removed} removed."
            )
        try:
            general = fetch_general_election_candidates(cycle)
        except RateLimited as exc:
            print(f"Pre-general filings: {exc}. Ballot flags left as they were.")
            return
        rows = session.query(Candidacy).filter(Candidacy.election_year == cycle).all()
        for candidacy in rows:
            candidacy.in_general_election = candidacy.fec_candidate_id in general
        session.commit()
        print(f"{sum(c.in_general_election for c in rows)} candidacies filed a pre-general report.")
        # Hand-maintained nominees' campaign sites, so the positions worker can read them.
        filled = ballot_nominees.fill_websites(session)
        session.commit()
        print(f"{filled} nominees got a campaign website from services/ballot_nominees.py.")
    finally:
        session.close()


@dataclass
class FinanceTarget:
    """One official to sync, with the FEC IDs to sync them for.

    candidacy is set for someone running this cycle; a member not running
    has None.
    """
    official: Official
    fec_ids: list
    candidacy: Candidacy = None


def finance_targets(session, sources, cycle=None, state=None, office=None, official_id=None):
    """Candidacies worth a detail sync and/or current members not covered by one.

    A sitting member running this cycle is synced through their candidacy,
    with their other IDs for the seat they hold after it, so a House member
    running for the Senate keeps their House history. state and office only
    narrow the candidacies.
    """
    targets = []
    covered = set()
    if "candidates" in sources:
        query = session.query(Candidacy).filter(
            Candidacy.election_year == (cycle or current_cycle()),
            Candidacy.receipts >= CANDIDATE_DETAIL_MIN_RECEIPTS,
        )
        if state:
            query = query.filter(Candidacy.state == state.upper())
        if office:
            query = query.filter(Candidacy.office == office.upper())
        if official_id:
            query = query.filter(Candidacy.official_id == official_id)
        for candidacy in query.order_by(Candidacy.receipts.desc()):
            official = candidacy.official
            fec_ids = [candidacy.fec_candidate_id]
            if official.level != CANDIDATE_LEVEL:
                held = fec_ids_for_office(official.fec_candidate_ids, official.office)
                fec_ids += [fec_id for fec_id in held if fec_id not in fec_ids]
            targets.append(FinanceTarget(official, fec_ids, candidacy))
            covered.add(official.id)
    if "members" in sources:
        query = session.query(Official).filter(Official.fec_candidate_ids.isnot(None))
        if official_id:
            query = query.filter(Official.id == official_id)
        else:
            query = query.filter(Official.current_member.is_(True), Official.level == "federal")
        for official in query.order_by(Official.id):
            fec_ids = fec_ids_for_office(official.fec_candidate_ids, official.office)
            if official.id not in covered and fec_ids:
                targets.append(FinanceTarget(official, fec_ids))
    return targets


def outside_spending_refresh_days(candidacy, today):
    election = general_election_date(candidacy.election_year)
    final_weeks = timedelta(0) <= election - today <= timedelta(days=OUTSIDE_SPENDING_FINAL_DAYS)
    if final_weeks and candidacy.in_general_election:
        return OUTSIDE_SPENDING_FINAL_REFRESH_DAYS
    return OUTSIDE_SPENDING_REFRESH_DAYS


def totals_due(target, last_synced, today):
    """New filings for a candidacy, stale outside spending, or a member's weekly look."""
    candidacy = target.candidacy
    if candidacy is None:
        return last_synced is None or (today - last_synced.date()).days >= MEMBER_REFRESH_DAYS
    if candidacy.detail_fetched_at is None:
        return True
    if candidacy.coverage_end_date != candidacy.detail_coverage_end_date:
        return True
    if is_completed(candidacy.election_year, today):
        return False
    age = (today - candidacy.detail_fetched_at.date()).days
    return age >= outside_spending_refresh_days(candidacy, today)


def _latest_by_official(session, column):
    return dict(
        session.query(column.class_.official_id, func.max(column))
        .group_by(column.class_.official_id)
        .all()
    )


def due_targets(session, kind, targets, today, force=False):
    """The targets with work to do, in the order to do it."""
    last_totals = _latest_by_official(session, OfficialFinanceTotal.fetched_at)
    if kind == "totals":
        def last_synced(target):
            if target.candidacy is not None:
                return target.candidacy.detail_fetched_at
            return last_totals.get(target.official.id)

        due = [t for t in targets if force or totals_due(t, last_synced(t), today)]
        # Never synced first, then the longest waiting; richest first among equals.
        return sorted(due, key=lambda t: (
            last_synced(t) is not None,
            last_synced(t) or datetime.min,
            -(t.candidacy.receipts or 0) if t.candidacy is not None else 0,
        ))

    # PACs build on totals rows, so they wait for a totals sync. Which periods
    # need fetching is pac_sync_due's call; an up-to-date official costs nothing.
    last_pacs = _latest_by_official(session, PacContributionSync.fetched_at)
    ready = [
        t for t in targets
        if (t.candidacy.detail_fetched_at is not None if t.candidacy is not None
            else t.official.id in last_totals)
    ]
    return sorted(ready, key=lambda t: (
        t.official.id in last_pacs, last_pacs.get(t.official.id) or datetime.min, t.official.id,
    ))


def sync_target(session, kind, target, today=None):
    official, candidacy = target.official, target.candidacy
    if kind == "pacs":
        return sync_official_pacs(session, official, today, fec_ids=target.fec_ids)
    stats = sync_official_finance(session, official, today, fec_ids=target.fec_ids)
    if candidacy is not None:
        if official.level == CANDIDATE_LEVEL:
            stats["website"] = refresh_candidate_website(official, candidacy.fec_candidate_id)
        candidacy.detail_fetched_at = datetime.now(timezone.utc).replace(tzinfo=None)
        candidacy.detail_coverage_end_date = candidacy.coverage_end_date
    return stats


def run_finance(kind, sources, cycle=None, state=None, office=None, official_id=None,
                limit=None, max_minutes=None, max_requests=None, today=None):
    """`totals` or `pacs` for the due targets, within time and request budgets."""
    ensure_schema()
    if not FEC_API_KEY:
        print("WARNING: FEC_API_KEY is not set; using DEMO_KEY, which allows only a handful of requests.")
    today = today or date.today()
    deadline = time.monotonic() + max_minutes * 60 if max_minutes else None
    set_request_budget(max_requests)
    session = SessionLocal()
    try:
        targets = finance_targets(session, sources, cycle, state, office, official_id)
        if not targets:
            print("Nothing to sync. Run `crosswalk` (members) or `candidates` first.")
            return
        # Naming an official syncs them whether or not anything is due.
        due = due_targets(session, kind, targets, today, force=bool(official_id))
        if limit:
            due = due[:limit]
        print(f"{len(due)} of {len(targets)} targets due for {kind}.")
        synced = idle = failed = 0
        for index, target in enumerate(due, start=1):
            if deadline and time.monotonic() > deadline:
                print(f"Time budget of {max_minutes} minutes used; stopping. Re-run to continue.")
                break
            left = requests_left()
            if left is not None and left < TARGET_REQUEST_RESERVE:
                print(f"Request budget of {max_requests} used; stopping. Re-run to continue.")
                break
            official = target.official
            label = f"[{index}/{len(due)}] {' '.join(target.fec_ids)} {official.display_name}"
            used_before = _request_budget["used"]
            try:
                stats = sync_target(session, kind, target, today)
                session.commit()
            except (RateLimited, BudgetSpent) as exc:
                session.rollback()
                print(f"{label}\n  {exc}. Stopping; re-run later to continue.")
                break
            except Exception as exc:
                session.rollback()
                failed += 1
                print(f"{label}\n  Failed: {exc}")
                continue
            if _request_budget["used"] == used_before:
                # PACs already up to date; not worth a log line each.
                idle += 1
                continue
            synced += 1
            print(f"{label}\n  {stats}")
        print(
            f"Done: {synced} synced, {idle} already up to date, {failed} failed, {len(due)} due; "
            f"{_request_budget['used']} requests."
        )
    finally:
        session.close()


def main():
    parser = argparse.ArgumentParser(description="Campaign finance from OpenFEC.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "crosswalk",
        help="Load FEC and OpenSecrets IDs and leadership posts onto officials from congress-legislators.",
    )
    totals = subparsers.add_parser(
        "totals",
        help="Fetch campaign totals and breakdowns for whoever has new filings.",
    )
    pacs = subparsers.add_parser(
        "pacs",
        help="Fetch every itemized PAC gift that is due (run totals first).",
    )
    candidates = subparsers.add_parser(
        "candidates",
        help="Load everyone running for the House or Senate in a cycle into candidacies.",
    )
    candidates.add_argument("--cycle", type=int, help="Election year (default: the next even year).")
    candidates.add_argument("--office", choices=sorted(CANDIDATE_OFFICES), help="Only S or H.")
    candidates.add_argument("--state", help="Only this postal abbreviation.")
    for sub in (totals, pacs):
        group = sub.add_mutually_exclusive_group()
        group.add_argument(
            "--candidates",
            action="store_true",
            help=f"This cycle's candidacies that raised at least ${CANDIDATE_DETAIL_MIN_RECEIPTS:,.0f}, "
                 "instead of current members.",
        )
        group.add_argument(
            "--all", action="store_true", help="Candidacies and the current members not running."
        )
        sub.add_argument("--official-id", help="Only this official, whether or not anything is due.")
        sub.add_argument("--limit", type=int, help="Stop after this many officials.")
        sub.add_argument("--cycle", type=int, help="Candidacies' election year.")
        sub.add_argument("--state", help="Only candidacies in this postal abbreviation.")
        sub.add_argument("--office", choices=sorted(CANDIDATE_OFFICES), help="Only S or H candidacies.")
        sub.add_argument(
            "--max-minutes",
            type=float,
            help="Stop starting new officials after this many minutes; the next run continues.",
        )
        sub.add_argument(
            "--max-requests",
            type=int,
            help="Stop after this many OpenFEC requests; the next run continues.",
        )
    args = parser.parse_args()

    if args.command == "crosswalk":
        run_crosswalk()
    elif args.command == "candidates":
        run_candidates(
            cycle=args.cycle, offices=[args.office] if args.office else None, state=args.state
        )
    else:
        if args.all:
            sources = {"candidates", "members"}
        else:
            sources = {"candidates"} if args.candidates else {"members"}
        run_finance(
            args.command,
            sources,
            cycle=args.cycle,
            state=args.state,
            office=args.office,
            official_id=args.official_id,
            limit=args.limit,
            max_minutes=args.max_minutes,
            max_requests=args.max_requests,
        )


if __name__ == "__main__":
    main()
