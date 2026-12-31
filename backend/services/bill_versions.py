"""Which version of a bill its CRS summary describes, and whether the text
changed after that. Shared by the summary refresh (bill_summaries.py) and the
bill API."""

from __future__ import annotations

import re
from datetime import date


def is_introduced(version: str | None) -> bool:
    """Whether a version (Congress.gov actionDesc) is the bill as introduced."""
    return (version or "").startswith("Introduced")


_PASSED_RE = re.compile(
    r"\bpass(?:ed)?\b|\bagreed to in (?:the )?(?:house|senate)\b|\bagree to the resolution\b", re.IGNORECASE
)
# "text of amendment in the nature of a substitute: CR H123" is how the House
# records passing a text other than the introduced one.
_AMENDED_RE = re.compile(
    r"\bas amended\b|\bwith (?:an )?amendments?\b|\btext of amendment in the nature of a substitute\b",
    re.IGNORECASE,
)


def amended_since_summary(
    version: str | None, version_date: date | None, actions: list[dict] | None
) -> date | None:
    """The day a chamber passed an amended text that the summary, still the
    one written at introduction, doesn't cover. None when it is current, or
    when we can't tell (no version or no actions stored)."""
    if not is_introduced(version):
        return None
    since = version_date.isoformat() if version_date else ""
    dates = [
        action.get("date") or ""
        for action in actions or []
        if (action.get("date") or "") >= since
        and _PASSED_RE.search(action.get("text") or "")
        and _AMENDED_RE.search(action.get("text") or "")
    ]
    latest = max(dates, default="")
    return date.fromisoformat(latest[:10]) if latest else None
