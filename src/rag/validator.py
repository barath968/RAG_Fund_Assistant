"""P2 Task 4: Enforce response contract on generated draft answers."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from src.common.config import PROJECT_ROOT, load_schemes
from src.common.logging import get_logger
from src.rag.retriever import RetrievalHit
from src.rag.schemas import AskResponse

logger = get_logger("faq_rag.validator")

MANIFEST_PATH = PROJECT_ROOT / "data" / "manifest" / "index_manifest.json"
GROWW_PREFIX = "https://groww.in/mutual-funds/"
AMFI_EDUCATION_URL = "https://www.amfiindia.com/investor-corner"
FOOTER_PREFIX = "Last updated from sources:"

INSUFFICIENT_EVIDENCE_REPLY = (
    "I cannot confirm that from the available Groww scheme information."
)

BANNED_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.I)
    for p in (
        r"\byou should invest\b",
        r"\bshould (?:buy|sell|hold|invest)\b",
        r"\bbetter fund\b",
        r"\bbest fund\b",
        r"\brecommend(?:ed|ation)?\b",
        r"\bbuy this\b",
        r"\bsell this\b",
        r"\bmust invest\b",
        r"\bguaranteed returns?\b",
        r"\bwhich fund is better\b",
        r"\binvestment advice\b",
    )
)

_URL_RE = re.compile(r"https?://\S+", re.I)
_FOOTER_RE = re.compile(
    r"(?im)^\s*Last updated from sources:\s*.*$"
)


def split_sentences(text: str) -> list[str]:
    """Split into sentences without breaking decimals like 0.73% or 1.25."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    return [p.strip() for p in parts if p.strip()]


def count_sentences(text: str) -> int:
    return len(split_sentences(text))


def enforce_max_sentences(text: str, max_sentences: int = 3) -> str:
    sentences = split_sentences(text)
    if len(sentences) <= max_sentences:
        return " ".join(sentences).strip()
    return " ".join(sentences[:max_sentences]).strip()


def contains_banned_phrase(text: str) -> bool:
    return any(p.search(text or "") for p in BANNED_PATTERNS)


def _strip_urls_and_footer(text: str) -> str:
    text = _FOOTER_RE.sub("", text or "")
    text = _URL_RE.sub("", text)
    return re.sub(r"\s+", " ", text).strip(" \n\t-")


def _date_from_iso(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if not value:
        return None
    # Prefer YYYY-MM-DD prefix when present.
    if re.match(r"^\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return value[:10] if len(value) >= 10 else value


def load_manifest_date(manifest_path: Path | None = None) -> str | None:
    path = manifest_path or MANIFEST_PATH
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return _date_from_iso(str(data.get("last_refresh_date") or data.get("indexed_at") or ""))


def resolve_last_updated(
    hits: Sequence[RetrievalHit] | Sequence[dict],
    *,
    manifest_path: Path | None = None,
) -> str | None:
    for hit in hits:
        if isinstance(hit, RetrievalHit):
            fetched = hit.fetched_at
        else:
            fetched = str(hit.get("fetched_at") or "")
        dated = _date_from_iso(fetched)
        if dated:
            return dated
    return load_manifest_date(manifest_path)


def resolve_citation_url(
    hits: Sequence[RetrievalHit] | Sequence[dict],
    *,
    scheme_id: str | None = None,
) -> str | None:
    for hit in hits:
        if isinstance(hit, RetrievalHit):
            url = hit.source_url
        else:
            url = str(hit.get("source_url") or "")
        url = (url or "").strip()
        if url.startswith(GROWW_PREFIX):
            return url
    if scheme_id:
        for scheme in load_schemes():
            if scheme.scheme_id == scheme_id and scheme.url.startswith(GROWW_PREFIX):
                return scheme.url
    return None


def validate_factual_answer(
    draft_text: str,
    hits: Sequence[RetrievalHit] | Sequence[dict],
    *,
    scheme_id: str | None = None,
    manifest_path: Path | None = None,
) -> AskResponse:
    """
    Validate/normalize a generator draft into the response contract.

    - ≤3 sentences
    - exactly one Groww citation_url (field; not necessarily inlined in text)
    - footer date appended in text + last_updated_from_sources field
    - banned advisory phrases → refusal
    """
    sid = (scheme_id or "").strip() or None
    raw = _strip_urls_and_footer(draft_text or "")

    if contains_banned_phrase(raw):
        logger.info("Banned advisory phrase detected — returning refusal")
        return AskResponse(
            type="refusal",
            text=(
                "I can only share factual scheme information, not investment advice. "
                "For investor education, see AMFI resources."
            ),
            citation_url=AMFI_EDUCATION_URL,
            last_updated_from_sources=None,
            scheme_id=sid,
            kind="advisory",
        )

    if not raw:
        raw = INSUFFICIENT_EVIDENCE_REPLY

    body = enforce_max_sentences(raw, max_sentences=3)
    citation = resolve_citation_url(hits, scheme_id=sid)
    last_updated = resolve_last_updated(hits, manifest_path=manifest_path)

    # Factual answers require a Groww citation when possible.
    if not citation or not citation.startswith(GROWW_PREFIX):
        logger.warning("Missing Groww citation for scheme=%s", sid or "-")
        return AskResponse(
            type="refusal",
            text=(
                "I can only share factual scheme information grounded in Groww sources, "
                "and a valid citation is unavailable for this answer."
            ),
            citation_url=AMFI_EDUCATION_URL,
            last_updated_from_sources=None,
            scheme_id=sid,
            kind="out_of_scope",
        )

    if not last_updated:
        last_updated = (
            load_manifest_date(manifest_path)
            or datetime.now(timezone.utc).date().isoformat()
        )

    text = f"{body}\n\n{FOOTER_PREFIX} {last_updated}".strip()
    # Body alone must remain ≤3 sentences; footer is separate line.
    if count_sentences(body) > 3:
        body = enforce_max_sentences(body, 3)
        text = f"{body}\n\n{FOOTER_PREFIX} {last_updated}".strip()

    return AskResponse(
        type="answer",
        text=text,
        citation_url=citation,
        last_updated_from_sources=last_updated,
        scheme_id=sid,
        kind="factual",
    )
