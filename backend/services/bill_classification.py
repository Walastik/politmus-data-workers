"""Bill classification (TLDR, ELI5, policy intents) from CRS summaries:
output schema, CRS HTML to text, short/long-bill model calls, citation
verification, merging, and versioning.

Intents use the same target / mechanism / direction / magnitude vocabulary as
bill_effects (services/bill_effects.py), so validated intents can also be
stored there for vote scoring.

The prompts are not in the repo: they live in the gitignored
backend/scripts/llm_config.py (see llm_config.example.py there). The output
schema below is public, like the frontend type it feeds
(frontend/src/types.ts ClassificationMetadata).
"""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from services.bill_effects import (
    BillEffectsOutput,
    Direction,
    ExtractedEffect,
    LABEL_RULES,
    LEGAL_FORCE_DEFINITIONS,
    LegalForce,
    Magnitude,
    Mechanism,
    Relation,
    clean_target_name,
    slugify_target,
)
from services.official_positions import (
    SourceText,
    chunk_source,
    clean_quote,
    is_bill_name,
    quote_in_text,
)

# Bump when the output schema, input text, or validation rules change so
# every bill is re-classified on the next run.
SCHEMA_VERSION = "bills-v3"

DEFAULT_CHUNK_CHARS = 10_000
MIN_SUMMARY_CHARS = 20
# Most intents saved per bill. Only the largest bills (reconciliation, NDAA)
# get near it; past it, every part of the summary still keeps its strongest.
MAX_INTENTS = 200
# Most intents listed in the TLDR/ELI5 call for a long bill, so the list fits
# the context window beside the summary's opening.
MAX_SUMMARY_INTENTS = 60
# Long enough to keep a trailing condition ("... in order to receive the match").
LISTED_CITATION_CHARS = 400
# The cap before "intents_cut" was recorded. It kept the earliest of equally
# strong intents, so a bill saved with exactly this many may have lost its end.
OLD_MAX_INTENTS = 60
# Start of the summary shown with later chunks, so the model can tell a
# provision that serves the bill's purpose (core) from an add-on (secondary).
OVERVIEW_CONTEXT_CHARS = 1500
# Longest summary of the bill as introduced (and as it stands) the change check
# reads. Past it, one call can't see both whole, and it would report parts it
# was not shown as added or removed.
MAX_COMPARED_CHARS = 12_000
SOURCE_CRS_SUMMARY = "crs_summary"

REJECT_CITATION = "citation not in summary"
REJECT_BILL_TARGET = "bill name as target"
REJECT_ADMIN_FUNDING = "money to implement another provision"

STATUS_OK = "ok"
STATUS_INCOMPLETE = "incomplete"
STATUS_FAILED = "failed"
STATUS_NO_SUMMARY = "no_summary"


# -- schema ------------------------------------------------------------------


class BillIntent(BaseModel):
    """One policy intent. citation comes first so the model quotes the
    summary before it labels anything."""

    model_config = ConfigDict(extra="forbid")

    citation: str = Field(description="One or two consecutive sentences copied verbatim from the summary.")
    target: str = Field(description="Policy noun acted on, e.g. ICE, Medicaid, Voting Eligibility. Never a bill name.")
    mechanism: Mechanism = Field(description="funding, regulation, oversight, or taxation.")
    direction: Direction = Field(description="increase, decrease, maintain, or mixed.")
    magnitude: Magnitude = Field(description="low, medium, or high.")
    relation: Relation = Field(
        description=(
            "core if the effect is part of the bill's stated purpose (its title and overview); "
            "secondary if it is an add-on unrelated to that purpose."
        )
    )
    legal_force: LegalForce = Field(
        description=(
            "binding if the text requires or changes something directly; conditional if it applies "
            "only when someone opts in; advisory if it only asks someone to consider, study, or "
            "report; expresses_view for a sense of Congress or findings."
        )
    )
    rationale: str = Field(description="One sentence on why this label fits the citation.")


def _required_text(value: str) -> str:
    value = (value or "").strip()
    if len(value) < MIN_SUMMARY_CHARS:
        raise ValueError(f"must be at least {MIN_SUMMARY_CHARS} characters")
    return value


class BillSummaries(BaseModel):
    """TLDR and ELI5 only: the final call for long bills, and the retry when
    a full classification came back without them."""

    model_config = ConfigDict(extra="forbid")

    tldr: str = Field(
        min_length=MIN_SUMMARY_CHARS,
        description=(
            "One or two plain sentences on what the bill does. Keep each provision's legal force: "
            "if the bill only asks someone to consider a change, say so."
        ),
    )
    eli5: str = Field(
        min_length=MIN_SUMMARY_CHARS,
        description=(
            "The bill explained in plain language for a general reader. Keep specific "
            "real-world terms (e.g. 'data center') and explain them briefly instead of "
            "replacing them with vague descriptions. Keep each provision's legal force: never "
            "describe 'consider' or 'may' as 'must'."
        ),
    )

    @field_validator("tldr", "eli5")
    @classmethod
    def strip_and_require(cls, value: str) -> str:
        return _required_text(value)


class BillClassification(BillSummaries):
    """Full output for a bill whose summary fits in one call. tldr and eli5
    come before intents so a long intent list cannot crowd them out."""

    intents: list[BillIntent] = Field(description="Distinct policy intents, each with a verbatim citation.")


class BillIntentsOnly(BaseModel):
    """Output for one chunk of a long summary."""

    model_config = ConfigDict(extra="forbid")

    intents: list[BillIntent] = Field(description="Distinct policy intents in this part, each with a verbatim citation.")


CHANGE_REPLACED, CHANGE_REVISED, CHANGE_SAME = "replaced", "revised", "same"
# Topics or provisions named in a change note before "and N more".
MAX_CHANGES_NAMED = 3


class VersionComparison(BaseModel):
    """The model's comparison of a bill as introduced and as it stands."""

    model_config = ConfigDict(extra="forbid")

    original_topics: list[str] = Field(
        min_length=1,
        description="The 1 to 3 main topics of the introduced bill, each a noun phrase of at most 10 words.",
    )
    current_topics: list[str] = Field(
        min_length=1,
        description="The 1 to 3 main topics of the bill now, each a noun phrase of at most 10 words.",
    )
    same_subject: bool = Field(
        description="false if the original provisions are gone and the bill is now about something else."
    )
    added: list[str] = Field(
        description=(
            "Provisions the bill has now that the introduced bill did not, each a phrase of at most 15 words, "
            "starting with any unrelated to the original subject. Empty if there are none."
        )
    )
    removed: list[str] = Field(
        description="Provisions the introduced bill had that are gone, each a phrase of at most 15 words. Empty if none."
    )


@dataclass(frozen=True)
class BillChange:
    """How a bill's text moved between its introduction and now."""

    kind: str
    note: str = ""

    @classmethod
    def of(cls, result: VersionComparison) -> "BillChange":
        """The sentences are assembled here: left to write them, the model
        often described the two summaries instead of the bill. A provision is
        only called "newly mentioned", since a later summary can also just be
        more thorough."""
        added, removed = _clean_items(result.added), _clean_items(result.removed)
        if not result.same_subject:
            return cls(
                CHANGE_REPLACED,
                f"As introduced: {_named(_clean_items(result.original_topics))}. "
                f"Now: {_named(_clean_items(result.current_topics))}.",
            )
        parts = [
            f"{label}: {_named(items)}."
            for label, items in (("Newly mentioned", added), ("No longer mentioned", removed))
            if items
        ]
        return cls(CHANGE_REVISED, " ".join(parts)) if parts else cls(CHANGE_SAME)


# "Specifies the deadline as April 15, 2031": a detail one summary spells out,
# not a provision the other version lacked.
_DETAIL_RE = re.compile(r"(?:explicitly |further )?(?:specif|clarif|defin|explain|not(?:e|ing)\b)", re.IGNORECASE)


def _phrase(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().rstrip(".;")


def _clean_items(items: list[str]) -> list[str]:
    return [item for item in map(_phrase, items) if item and not _DETAIL_RE.match(item)]


def _named(items: list[str]) -> str:
    rest = len(items) - MAX_CHANGES_NAMED
    return "; ".join(items[:MAX_CHANGES_NAMED]) + (f"; and {rest} more" if rest > 0 else "")


class IncompleteSummaries(ValueError):
    """The model returned intents but a blank or missing tldr/eli5."""


@dataclass(frozen=True)
class BillSnapshot:
    """Plain copy of the Bill fields the classifier needs.

    Model calls run on worker threads and outlive any DB transaction, so
    they never see ORM objects.
    """

    id: str
    title: str | None = None
    policy_area: str | None = None
    sponsor_name: str | None = None
    sponsor_party: str | None = None
    bipartisan_type: str | None = None
    status: str | None = None
    latest_action_text: str | None = None
    summary: str | None = None
    introduced_summary: str | None = None

    @classmethod
    def of(cls, bill) -> "BillSnapshot":
        return cls(
            bill.id,
            bill.title,
            bill.policy_area,
            bill.sponsor_name,
            bill.sponsor_party,
            bill.bipartisan_type,
            bill.status,
            bill.latest_action_text,
            bill.summary,
            bill.introduced_summary,
        )

    @property
    def input_hash(self) -> str:
        return input_hash(self.title, self.policy_area, self.summary, self.introduced_summary)


@dataclass
class ClassificationResult:
    tldr: str
    eli5: str
    intents: list[BillIntent]
    rejected: dict[str, int] = field(default_factory=dict)
    chunks: int = 1
    cut: int = 0  # intents over MAX_INTENTS that were not kept
    change: BillChange | None = None  # None: never compared with the introduced version

    def metadata(self, *, model: str, version: str, classified_at: str) -> dict:
        """JSON for bills.classification_metadata. tldr / eli5 / intents are
        what the frontend reads; the rest is provenance."""
        return {
            "tldr": self.tldr,
            "eli5": self.eli5,
            "intents": [
                {
                    "target": i.target,
                    "mechanism": i.mechanism,
                    "direction": i.direction,
                    "magnitude": i.magnitude,
                    "relation": i.relation,
                    "legal_force": i.legal_force,
                    "rationale": i.rationale,
                    "citation": i.citation,
                }
                for i in self.intents
            ],
            "model": model,
            "version": version,
            "classified_at": classified_at,
            "source": SOURCE_CRS_SUMMARY,
            "chunks": self.chunks,
            "rejected": {reason: n for reason, n in self.rejected.items() if n},
            "intents_cut": self.cut,
            **({"change": asdict(self.change)} if self.change else {}),
        }

    def effects_output(self) -> BillEffectsOutput:
        """The intents as bill_effects rows (citation kept in the rationale)."""
        return BillEffectsOutput(effects=[
            ExtractedEffect(
                target_name=i.target,
                mechanism=i.mechanism,
                direction=i.direction,
                magnitude=i.magnitude,
                rationale=f'{i.rationale.strip()} "{i.citation}"'.strip(),
                relation=i.relation,
                legal_force=i.legal_force,
            )
            for i in self.intents
        ])


# -- hashing / versions ------------------------------------------------------


def input_hash(
    title: str | None, policy_area: str | None, summary: str | None, introduced_summary: str | None = None
) -> str:
    """What the classification depends on. Status and latest action are left
    out so a bill moving through Congress is not re-classified each step.
    introduced_summary only counts when there is one, so bills whose text never
    changed keep the hash they had before it existed. Must match INPUT_HASH_SQL."""
    value = f"{title or ''}\n{policy_area or ''}\n{summary or ''}"
    if introduced_summary:
        value += f"\n{introduced_summary}"
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


INPUT_HASH_SQL = (
    "encode(sha256(convert_to("
    "coalesce(bills.title, '') || chr(10) || coalesce(bills.policy_area, '') "
    "|| chr(10) || coalesce(bills.summary, '') "
    "|| coalesce(chr(10) || nullif(bills.introduced_summary, ''), ''), 'UTF8')), 'hex')"
)


def classifier_version(prompts: tuple[str, ...], model: str) -> str:
    """Changes whenever the schema, a local prompt, or the model changes."""
    digest = hashlib.sha256("\0".join(prompts).encode("utf-8")).hexdigest()[:12]
    return f"{SCHEMA_VERSION}|p{digest}|{model}"


def model_from_version(version: str | None) -> str | None:
    """The model part of a classifier_version string, or None if it has none."""
    parts = (version or "").split("|", 2)
    if len(parts) < 3 or not parts[2].strip():
        return None
    return parts[2].strip()


def metadata_is_complete(metadata) -> bool:
    """Legacy rows were saved without checks; these lack a TLDR/ELI5/intents."""
    if not isinstance(metadata, dict):
        return False
    return (
        isinstance(metadata.get("intents"), list)
        and bool(str(metadata.get("tldr") or "").strip())
        and bool(str(metadata.get("eli5") or "").strip())
    )


# -- CRS summary HTML -> text with headings ----------------------------------

_HEADING_TAG_RE = re.compile(r"<h[1-6][^>]*>(.*?)</h[1-6]\s*>", re.IGNORECASE | re.DOTALL)
# A paragraph that is only bold text: CRS's title / subtitle / section labels.
_BOLD_PARA_RE = re.compile(
    r"<p[^>]*>\s*<(strong|b)\b[^>]*>(.*?)</\1\s*>\s*</p\s*>", re.IGNORECASE | re.DOTALL
)
_LI_RE = re.compile(r"<li\b[^>]*>", re.IGNORECASE)
_BLOCK_RE = re.compile(
    r"</?(p|div|ul|ol|li|h[1-6]|table|tr|blockquote|section)\b[^>]*>|<br\s*/?>", re.IGNORECASE
)
_TAG_RE = re.compile(r"<[^>]+>")
_SPACES_RE = re.compile(r"[ \t\r\f\v ]+")
_MAX_HEADING_CHARS = 200


def _inline(fragment: str) -> str:
    text = html_lib.unescape(_TAG_RE.sub("", fragment))
    return _SPACES_RE.sub(" ", text).strip()


def summary_text(summary: str | None) -> str:
    """CRS summary HTML as plain text with "## " heading lines.

    Bold-only paragraphs and <h*> become headings (consecutive headings,
    e.g. a title and its first subtitle, are joined), so chunk_source can
    split at title/subtitle boundaries; every other paragraph, including
    each "(Sec. 101)" paragraph, stays a paragraph, so long sections split
    between provisions. Nothing is truncated.
    """
    if not summary or not summary.strip():
        return ""

    def heading(match, group):
        text = _inline(match.group(group))
        if not text or len(text) > _MAX_HEADING_CHARS:
            return f"\n\n{text}\n\n"
        return f"\n\n## {text}\n\n"

    value = _HEADING_TAG_RE.sub(lambda m: heading(m, 1), summary)
    value = _BOLD_PARA_RE.sub(lambda m: heading(m, 2), value)
    value = _LI_RE.sub("\n- ", value)
    value = _BLOCK_RE.sub("\n\n", value)
    value = html_lib.unescape(_TAG_RE.sub("", value))
    lines = [_SPACES_RE.sub(" ", line).strip() for line in value.splitlines()]

    # Paragraphs separated by one blank line; consecutive headings joined.
    blocks: list[str] = []
    current: list[str] = []
    for line in lines + [""]:
        if line:
            current.append(line)
            continue
        if current:
            blocks.append(" ".join(current) if not current[0].startswith("- ") else "\n".join(current))
            current = []
    merged: list[str] = []
    for block in blocks:
        if block.startswith("## ") and merged and merged[-1].startswith("## "):
            merged[-1] = f"{merged[-1]} / {block[3:]}"
        else:
            merged.append(block)
    text = "\n\n".join(merged).strip()
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


# -- prompts -----------------------------------------------------------------


def describe_bill(bill: BillSnapshot) -> str:
    parts = [f"Bill ID: {bill.id}"]
    if bill.title:
        parts.append(f"Title: {bill.title}")
    if bill.policy_area:
        parts.append(f"Policy Area: {bill.policy_area}")
    if bill.sponsor_name:
        sponsor = bill.sponsor_name + (f" ({bill.sponsor_party})" if bill.sponsor_party else "")
        parts.append(f"Sponsor: {sponsor}")
    if bill.bipartisan_type:
        parts.append(f"Bipartisan Status: {bill.bipartisan_type}")
    if bill.status:
        parts.append(f"Legislative Status: {bill.status}")
    if bill.latest_action_text:
        parts.append(f"Latest Action: {bill.latest_action_text}")
    return "\n".join(parts)


_CITATION_RULE = (
    "Each intent's citation must be copied word for word from the summary text "
    "above (one or two consecutive sentences, no ellipses); intents whose citation "
    "is not in the text are discarded. Targets are policy nouns, never bill names."
)
_SUMMARY_RULE = f"tldr and eli5 are required and must each be at least {MIN_SUMMARY_CHARS} characters."
# For long bills, where the model otherwise retells the opening of the summary.
_COVERAGE_RULE = (
    "Cover the high-magnitude intents from the whole list, not just the beginning of the bill. "
    "Group related ones, and always name each health, food, or income program whose eligibility, "
    "requirements, or funding changes. Where a label and its quoted sentence seem to disagree, "
    "follow the sentence. If something is required only \"in order to receive\" money or another "
    "benefit, say so (\"to get X, states must do Y\"); never call it a requirement or mandate on its "
    "own. Do not add judgments the summary does not make. Keep the tldr to 3 sentences. Give an "
    "age, date, or dollar amount only if it is in the text above, exactly as written there."
)
# In the user message, not the local prompts, so it applies whatever
# llm_config.py says. The classic miss: "requires States to consider
# implementing a standard" summarized as "requires States to implement".
_LEGAL_FORCE_RULE = (
    "Keep the legal force of every provision exactly as the summary states it. "
    "\"Requires X to consider\", \"encourages\", \"may\", \"authorizes\", and \"sense of Congress\" "
    "are not mandates: never write them as \"requires X to\", \"must\", or \"ensures\" in the tldr, "
    "eli5, or rationale.\n"
    f"{LEGAL_FORCE_DEFINITIONS}"
)
_RETRY_NOTE = "Your previous answer left tldr or eli5 empty or too short. Write both."


def _messages(system: str, user: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": (system or "").strip()},
        {"role": "user", "content": user},
    ]


CHANGE_PROMPT = """You compare two official summaries of one U.S. bill: as it was \
introduced, and as it stands now. Congress can amend a bill along the way, even \
replace its whole text while keeping its number. Find what changed in the bill itself.

- Compare what the bill does, not how it is described. One summary is often more \
detailed than the other. A detail that explains a provision both have (an amount, a \
deadline, a definition, an exception, background on current law) is not an added or \
removed provision.
- A new title, year, or section number is not a provision.
- added: only what the current bill does that the introduced one did not do at all.
- removed: only what the introduced bill did that the current one does not do at all.
- When you are unsure whether something is new or just described more fully, leave it out.
- Use only what the two summaries say."""


def build_change_messages(bill: BillSnapshot, introduced: str, text: str) -> list[dict[str, str]]:
    return _messages(CHANGE_PROMPT, (
        f"Title: {bill.title or bill.id}\n\n"
        f"As introduced:\n<introduced>\n{introduced}\n</introduced>\n\n"
        f"As it stands now:\n<current>\n{text}\n</current>\n\n"
        "Return JSON matching the schema."
    ))


def _change_rule(change: BillChange | None) -> str:
    if change is None or not change.note:
        return ""
    return (
        f"This bill changed after it was introduced: {change.note}\n"
        "Its title may describe the original version. Explain what the bill does now, and say in both "
        "the tldr and the eli5, in one plain sentence, how it differs from the introduced version. "
        "Do not guess who changed it or why.\n\n"
    )


def build_full_messages(
    prompt: str, bill: BillSnapshot, text: str, change: BillChange | None = None
) -> list[dict[str, str]]:
    user = (
        f"Analyze this bill:\n{describe_bill(bill)}\n\n{_change_rule(change)}"
        f"Congressional Research Service (CRS) Summary:\n<summary>\n{text}\n</summary>\n\n"
        f"{_SUMMARY_RULE} {_CITATION_RULE}\n\n{LABEL_RULES}\n\n{_LEGAL_FORCE_RULE}\nReturn JSON matching the schema."
    )
    return _messages(prompt, user)


def build_chunk_messages(
    prompt: str, bill: BillSnapshot, chunk, number: int, total: int, overview: str = ""
) -> list[dict[str, str]]:
    where = f"Part {number} of {total} of the CRS summary" + (f", section: {chunk.heading}" if chunk.heading else "")
    context = (
        "Opening of the CRS summary, for judging the bill's purpose only (do not cite it):\n"
        f"<overview>\n{overview[:OVERVIEW_CONTEXT_CHARS]}\n</overview>\n\n"
        if overview and number > 1
        else ""
    )
    user = (
        f"Analyze this bill:\n{describe_bill(bill)}\n\n{context}{where}.\n<summary>\n{chunk.text}\n</summary>\n\n"
        "Return only the policy intents found in this part; the TLDR and ELI5 are written "
        f"separately. {_CITATION_RULE}\n\n{LABEL_RULES}\n\n{_LEGAL_FORCE_RULE}\nReturn JSON matching the schema."
    )
    return _messages(prompt, user)


def _shorten(text: str, limit: int = LISTED_CITATION_CHARS) -> str:
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def build_summary_messages(
    prompt: str,
    bill: BillSnapshot,
    overview: str,
    intents: list[BillIntent],
    *,
    retry: bool = False,
    change: BillChange | None = None,
) -> list[dict[str, str]]:
    # The label alone can be misread ("Oil and Gas Leasing / decrease"), so the
    # major ones carry the sentence they came from.
    listing = "\n".join(
        f"- {i.target} / {i.mechanism} / {i.direction} ({i.magnitude}, {i.legal_force})"
        + (f': "{_shorten(i.citation)}"' if i.magnitude == "high" else "")
        for i in intents
    ) or "- (none found)"
    user = (
        f"Analyze this bill:\n{describe_bill(bill)}\n\n{_change_rule(change)}"
        f"Beginning of the CRS summary:\n<summary>\n{overview}\n</summary>\n\n"
        f"Policy intents found across the whole summary:\n{listing}\n\n"
        f"Write the tldr and eli5 for the whole bill. {_SUMMARY_RULE} {_COVERAGE_RULE}\n\n{_LEGAL_FORCE_RULE}\n"
        "Return JSON matching the schema."
    )
    if retry:
        user += f"\n\n{_RETRY_NOTE}"
    return _messages(prompt, user)


# -- parsing -----------------------------------------------------------------

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def load_json(raw: str) -> dict:
    content = (raw or "").strip()
    if not content:
        raise ValueError("model returned an empty response")
    data = json.loads(_FENCE_RE.sub("", content).strip())
    if not isinstance(data, dict):
        raise ValueError("model returned JSON that is not an object")
    return data


def parse_intents(data: dict) -> list[BillIntent]:
    if "intents" not in data:
        raise ValueError("model output has no intents list")
    return BillIntentsOnly.model_validate({"intents": data["intents"]}).intents


def parse_summaries(data: dict) -> BillSummaries | None:
    """tldr and eli5, or None when either is missing, blank, or too short."""
    try:
        return BillSummaries.model_validate({"tldr": data.get("tldr") or "", "eli5": data.get("eli5") or ""})
    except ValidationError:
        return None


# -- verification and merge --------------------------------------------------

# CRS's stock sentence for an agency's own costs: "provides $15 million for
# FY2026 for the CMS to implement these provisions". Labelled as funding, it
# reads as more money for the program, even when the provisions cut it. Only
# "implement/administer/enforce these ..." counts: "to carry out the program"
# usually is the program's money.
_ADMIN_FUNDING_RE = re.compile(
    r"\bto (?:implement|administer|enforce) (?:these|this section's|the section's|such) "
    r"(?:new )?(?:provisions?|requirements?|restrictions?|limits?|limitations?|changes?)\b",
    re.IGNORECASE,
)


def is_admin_funding(intent: BillIntent) -> bool:
    """A funding intent whose only cited money is an agency's own costs."""
    if intent.mechanism != "funding" or not _ADMIN_FUNDING_RE.search(intent.citation):
        return False
    rest = [s for s in re.split(r"(?<=[.;])\s+", intent.citation) if not _ADMIN_FUNDING_RE.search(s)]
    return not re.search(r"\$|\bfund|\bappropriat|\bpayment|\bmatching rate", " ".join(rest), re.IGNORECASE)


def verify_intents(intents: list[BillIntent], source_text: str) -> tuple[list[BillIntent], dict[str, int]]:
    """Keep intents whose citation is in source_text, whose target is a usable
    policy noun, and that are not an agency's money to implement another
    provision. Returns kept intents and rejection counts."""
    kept: list[BillIntent] = []
    rejected = {REJECT_CITATION: 0, REJECT_BILL_TARGET: 0, REJECT_ADMIN_FUNDING: 0}
    for intent in intents:
        if not slugify_target(intent.target) or not quote_in_text(intent.citation, source_text):
            rejected[REJECT_CITATION] += 1
            continue
        if is_bill_name(intent.target):
            rejected[REJECT_BILL_TARGET] += 1
            continue
        if is_admin_funding(intent):
            rejected[REJECT_ADMIN_FUNDING] += 1
            continue
        kept.append(intent.model_copy(update={
            "target": clean_target_name(intent.target),
            "citation": clean_quote(intent.citation),
            "rationale": intent.rationale.strip(),
        }))
    return kept, rejected


_MAGNITUDE_RANK = {"low": 0, "medium": 1, "high": 2}
_MAGNITUDE_WEIGHT = {"low": 1, "medium": 2, "high": 3}


def _intent_key(intent: BillIntent) -> tuple[str, str]:
    return slugify_target(intent.target), intent.mechanism


def merge_intents(intents: list[BillIntent]) -> list[BillIntent]:
    """One intent per (target slug, mechanism), in first-seen order, then
    stable-sorted by magnitude.

    Directions vote, weighted by magnitude (high 3, medium 2, low 1); an
    exact tie between different directions becomes "mixed". The strongest
    intent in the winning direction supplies the citation and rationale, and
    the group keeps its highest magnitude.
    """
    groups: dict[tuple[str, str], list[BillIntent]] = {}
    for intent in intents:
        groups.setdefault(_intent_key(intent), []).append(intent)

    out: list[BillIntent] = []
    for items in groups.values():
        weights: dict[str, int] = {}
        for item in items:
            weights[item.direction] = weights.get(item.direction, 0) + _MAGNITUDE_WEIGHT[item.magnitude]
        best = max(weights.values())
        leaders = [d for d, w in weights.items() if w == best]
        direction = leaders[0] if len(leaders) == 1 else "mixed"
        pool = [i for i in items if i.direction == direction] or items
        chosen = max(pool, key=lambda i: _MAGNITUDE_RANK[i.magnitude])
        magnitude = max((i.magnitude for i in items), key=_MAGNITUDE_RANK.__getitem__)
        out.append(chosen.model_copy(update={"direction": direction, "magnitude": magnitude}))
    out.sort(key=lambda i: -_MAGNITUDE_RANK[i.magnitude])
    return out


def limit_intents(merged: list[BillIntent], parts: list[list[BillIntent]], limit: int) -> list[BillIntent]:
    """At most limit of the merged intents, in the same order.

    parts are the intents found in each part of the summary, in bill order;
    a merged intent belongs to the first part that found it. Each part's
    strongest intent is kept first, then the strongest of the rest, taking
    turns between parts so a tie does not always go to the start of the bill.
    """
    if len(merged) <= limit:
        return merged
    first_part: dict[tuple[str, str], int] = {}
    for number, intents in enumerate(parts):
        for intent in intents:
            first_part.setdefault(_intent_key(intent), number)

    started: set[int] = set()
    seen_at_magnitude: dict[tuple[int, str], int] = {}
    ranked = []
    for position, intent in enumerate(merged):  # strongest first
        part = first_part[_intent_key(intent)]
        turn = seen_at_magnitude.get((part, intent.magnitude), 0)
        ranked.append((part in started, -_MAGNITUDE_RANK[intent.magnitude], turn, part, position))
        started.add(part)
        seen_at_magnitude[(part, intent.magnitude)] = turn + 1
    return [merged[position] for position in sorted(row[-1] for row in sorted(ranked)[:limit])]


def _add_counts(total: dict[str, int], counts: dict[str, int]) -> None:
    for reason, n in counts.items():
        total[reason] = total.get(reason, 0) + n


# -- classification ----------------------------------------------------------


def compare_versions(bill: BillSnapshot, text: str, chat_fn: Callable) -> BillChange | None:
    """What changed since the bill was introduced, or None when there is
    nothing to compare or either summary is too long to read whole."""
    if "congressional disapproval" in (bill.title or "").lower():
        return None  # the law fixes their wording, so only the summary differs
    introduced = summary_text(bill.introduced_summary)
    if not introduced or max(len(introduced), len(text)) > MAX_COMPARED_CHARS:
        return None
    return BillChange.of(VersionComparison.model_validate(
        load_json(chat_fn(build_change_messages(bill, introduced, text), VersionComparison.model_json_schema()))
    ))


def _write_summaries(
    chat_fn, prompt, bill, overview, intents, *, retry_only=False, change=None
) -> BillSummaries:
    """The BillSummaries call, retried once with a note (retry_only: just the
    retry); raises IncompleteSummaries when tldr/eli5 are still missing."""
    for retry in ((True,) if retry_only else (False, True)):
        data = load_json(chat_fn(
            build_summary_messages(prompt, bill, overview, intents, retry=retry, change=change),
            BillSummaries.model_json_schema(),
        ))
        summaries = parse_summaries(data)
        if summaries is not None:
            return summaries
    raise IncompleteSummaries(
        f"tldr/eli5 still missing or under {MIN_SUMMARY_CHARS} characters after a retry"
    )


def classify_bill(
    bill: BillSnapshot,
    text: str,
    *,
    prompt: str,
    summary_prompt: str | None = None,
    chat_fn: Callable,
    concurrency: int = 2,
    chunk_chars: int = DEFAULT_CHUNK_CHARS,
    log: Callable[[str], None] | None = None,
) -> ClassificationResult:
    """Classify one bill from its summary text.

    A bill whose text changed since it was introduced is first compared with
    that version (compare_versions), so the tldr and eli5 can say what changed.

    Short summaries (<= chunk_chars): one full call; if it lacks tldr/eli5,
    one summaries-only call fills them in. Long summaries: one intents call
    per heading-aligned chunk (in parallel), merge, then one summaries call
    with the opening chunk and the merged intents. Citations are checked
    against the text the call saw. Raises on any failed call, so partial
    results are never returned; IncompleteSummaries when tldr/eli5 could not
    be produced.
    """
    if not text.strip():
        raise ValueError("bill has no summary text")
    summary_prompt = summary_prompt or prompt
    rejected: dict[str, int] = {}
    try:
        change = compare_versions(bill, text, chat_fn)
    except Exception as exc:
        raise RuntimeError(f"version comparison: {exc}") from exc

    if len(text) <= chunk_chars:
        data = load_json(chat_fn(build_full_messages(prompt, bill, text, change), BillClassification.model_json_schema()))
        kept, counts = verify_intents(parse_intents(data), text)
        _add_counts(rejected, counts)
        merged = merge_intents(kept)
        intents = limit_intents(merged, [kept], MAX_INTENTS)
        summaries = parse_summaries(data)
        if summaries is None:
            if log:
                log("    tldr/eli5 missing; asking for them separately...")
            summaries = _write_summaries(chat_fn, summary_prompt, bill, text, intents, retry_only=True, change=change)
        return ClassificationResult(
            summaries.tldr, summaries.eli5, intents, rejected, 1, cut=len(merged) - len(intents), change=change
        )

    chunks = chunk_source(SourceText(bill.id, text), chunk_chars)
    total = len(chunks)
    if log:
        log(f"  long summary ({len(text):,} chars): {total} chunk(s)...")

    def run(numbered):
        number, chunk = numbered
        try:
            data = load_json(chat_fn(
                build_chunk_messages(prompt, bill, chunk, number, total, chunks[0].text),
                BillIntentsOnly.model_json_schema(),
            ))
            result = verify_intents(parse_intents(data), chunk.text)
        except Exception as exc:
            where = f" [{chunk.heading}]" if chunk.heading else ""
            raise RuntimeError(f"chunk {number}/{total}{where}: {exc}") from exc
        if log:
            log(f"    chunk {number}/{total}: {len(result[0])} kept, {sum(result[1].values())} rejected")
        return result

    numbered = list(enumerate(chunks, start=1))
    workers = max(1, min(concurrency, total))
    if workers == 1:
        results = [run(item) for item in numbered]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(run, numbered))
    parts = [kept for kept, _ in results]
    for _, counts in results:
        _add_counts(rejected, counts)
    merged = merge_intents([intent for kept in parts for intent in kept])
    intents = limit_intents(merged, parts, MAX_INTENTS)
    listed = limit_intents(merged, parts, MAX_SUMMARY_INTENTS)
    try:
        summaries = _write_summaries(chat_fn, summary_prompt, bill, chunks[0].text, listed, change=change)
    except IncompleteSummaries:
        raise
    except Exception as exc:
        raise RuntimeError(f"summary call: {exc}") from exc
    return ClassificationResult(
        summaries.tldr, summaries.eli5, intents, rejected, total, cut=len(merged) - len(intents), change=change
    )
