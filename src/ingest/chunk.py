"""P1 Task 3: Facts-first + selective narrative chunking into JSONL."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

from src.common.config import PROJECT_ROOT, Scheme, load_schemes
from src.common.logging import get_logger

logger = get_logger("faq_rag.chunk")

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
CHUNKS_DIR = PROJECT_ROOT / "data" / "chunks"

# Approx token budget for Tier B splits (~4 chars/token heuristic).
MAX_NARRATIVE_CHARS = 2_000

# Tier A: required FAQ keys + useful extras (skip nulls).
FACT_SECTION_ORDER = (
    "expense_ratio",
    "exit_load",
    "min_sip",
    "lock_in",
    "riskometer",
    "benchmark",
    "fund_size",
    "nav",
    "min_lumpsum",
    "tax_implication",
    "stamp_duty",
    "fund_manager",
    "isin",
)

FACT_LABELS = {
    # Matches Groww fund-card figure (exclusive of GST & statutory charges).
    "expense_ratio": "expense ratio (Direct Plan, exclusive of GST & statutory charges)",
    "exit_load": "exit load",
    "min_sip": "minimum SIP amount",
    "lock_in": "lock-in period",
    "riskometer": "riskometer / risk level",
    "benchmark": "benchmark",
    "fund_size": "fund size (AUM)",
    "nav": "NAV",
    "min_lumpsum": "minimum lumpsum investment",
    "tax_implication": "tax implication",
    "stamp_duty": "stamp duty",
    "fund_manager": "fund manager(s)",
    "isin": "ISIN",
}

# FAQ Q&A keep/drop heuristics (case-insensitive).
FAQ_KEEP_PATTERNS = (
    # Do not keep Groww FAQ "expense ratio" answers — they often quote total TER
    # (incl. GST), while the fund card shows base_expense_ratio. Tier A facts win.
    r"\baum\b",
    r"assets?\s+under\s+management",
    r"\bnav\b",
    r"minimum\s+sip",
    r"min(?:imum)?\s+sip",
    r"lump\s*sum",
    r"lumpsum",
)
FAQ_DROP_PATTERNS = (
    r"returns?\s+does",
    r"kind\s+of\s+returns",
    r"how\s+to\s+invest",
    r"how\s+to\s+redeem",
    r"pe\s+and\s+pb",
    r"\bpe\b.*\bpb\b",
)

PII_LINE_PATTERNS = (
    re.compile(r"(?i)^(phone|e-?mail|email|website|address|custodian|registrar)\b"),
    re.compile(r"(?i)\b(?:\+?\d[\d\s\-()]{7,}\d)\b"),
    re.compile(r"(?i)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}"),
    re.compile(r"(?i)^https?://"),
    re.compile(r"(?i)^www\."),
)


@dataclass
class Chunk:
    chunk_id: str
    scheme_id: str
    amc: str
    scheme_name: str
    section: str
    text: str
    source_url: str
    fetched_at: str | None


def _load_facts(scheme_id: str, processed_dir: Path) -> dict[str, Any]:
    path = processed_dir / scheme_id / "facts.json"
    if not path.exists():
        raise FileNotFoundError(f"Missing facts.json for {scheme_id}: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _load_page_lines(scheme_id: str, processed_dir: Path) -> list[str]:
    path = processed_dir / scheme_id / "page.txt"
    if not path.exists():
        return []
    return path.read_text(encoding="utf-8").splitlines()


def _fact_text(scheme_name: str, key: str, value: Any, *, nav_date: str | None) -> str:
    label = FACT_LABELS.get(key, key.replace("_", " "))
    if key == "nav" and nav_date:
        return f"{scheme_name} {label}: {value} (as of {nav_date})."
    if key == "exit_load":
        # Value already reads like a sentence.
        text = str(value).strip()
        if text.lower().startswith("exit load"):
            return f"{scheme_name}: {text}"
        return f"{scheme_name} {label}: {text}"
    if key == "tax_implication":
        return f"{scheme_name} {label}: {value}"
    return f"{scheme_name} {label}: {value}."


def _tier_a_chunks(facts_doc: dict[str, Any]) -> list[Chunk]:
    scheme_id = facts_doc["scheme_id"]
    scheme_name = facts_doc["scheme_name"]
    amc = facts_doc["amc"]
    source_url = facts_doc["source_url"]
    fetched_at = facts_doc.get("fetched_at")
    facts = facts_doc.get("facts") or {}
    nav_date = facts.get("nav_date")

    chunks: list[Chunk] = []
    for key in FACT_SECTION_ORDER:
        value = facts.get(key)
        if value is None or str(value).strip() == "":
            continue
        text = _fact_text(scheme_name, key, value, nav_date=nav_date)
        chunks.append(
            Chunk(
                chunk_id=f"{scheme_id}::{key}::0",
                scheme_id=scheme_id,
                amc=amc,
                scheme_name=scheme_name,
                section=key,
                text=text,
                source_url=source_url,
                fetched_at=fetched_at,
            )
        )
    return chunks


def _find_line(lines: list[str], pattern: str, *, start: int = 0) -> int | None:
    regex = re.compile(pattern)
    for idx in range(start, len(lines)):
        if regex.match(lines[idx].strip()):
            return idx
    return None


def _slice_until(
    lines: list[str],
    start: int,
    stop_patterns: Iterable[str],
) -> list[str]:
    stop_res = [re.compile(p) for p in stop_patterns]
    out: list[str] = []
    for idx in range(start, len(lines)):
        stripped = lines[idx].strip()
        if idx > start and any(r.match(stripped) for r in stop_res):
            break
        out.append(lines[idx])
    return out


def _clean_block(lines: list[str]) -> str:
    cleaned: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
            continue
        if any(p.search(stripped) for p in PII_LINE_PATTERNS):
            continue
        # Drop Groww generic glossary definitions that sit above scheme facts.
        if stripped in {
            "Understand terms",
            "Annualised returns",
            "Absolute returns",
            "See All",
            "Check past data",
            "Compare",
            "View details",
            "...Read more",
        }:
            continue
        cleaned.append(stripped)
    text = "\n".join(cleaned).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def _split_long_text(text: str, *, max_chars: int = MAX_NARRATIVE_CHARS) -> list[str]:
    if len(text) <= max_chars:
        return [text] if text else []
    parts: list[str] = []
    paragraphs = re.split(r"\n\s*\n", text)
    buf = ""
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        candidate = f"{buf}\n\n{para}".strip() if buf else para
        if len(candidate) <= max_chars:
            buf = candidate
            continue
        if buf:
            parts.append(buf)
        if len(para) <= max_chars:
            buf = para
        else:
            # Hard-split very long paragraphs.
            for i in range(0, len(para), max_chars):
                chunk = para[i : i + max_chars].strip()
                if chunk:
                    parts.append(chunk)
            buf = ""
    if buf:
        parts.append(buf)
    return parts


def _extract_minimum_investments(lines: list[str]) -> str | None:
    start = _find_line(lines, r"(?i)^Minimum investments$")
    if start is None:
        return None
    block = _slice_until(
        lines,
        start,
        stop_patterns=(
            r"(?i)^Understand terms$",
            r"(?i)^Returns and rankings$",
            r"(?i)^Expense ratio$",
            r"(?i)^Exit load",
            r"(?i)^Fund management$",
            r"(?i)^About ",
            r"(?i)^FAQs?$",
            r"(?i)^Compare similar funds$",
            r"(?i)^Holdings",
        ),
    )
    text = _clean_block(block)
    return text or None


def _extract_exit_load_tax(lines: list[str]) -> str | None:
    start = _find_line(lines, r"(?i)^Exit load, stamp duty and tax$")
    if start is None:
        # Fallback: first scheme-specific "Exit load of ..." line after glossary.
        start = _find_line(lines, r"(?i)^Exit load of ")
        if start is None:
            return None
        # Include a short window around that line.
        block = lines[start : start + 8]
    else:
        block = _slice_until(
            lines,
            start,
            stop_patterns=(
                r"(?i)^Check past data$",
                r"(?i)^Compare similar funds$",
                r"(?i)^Fund management$",
                r"(?i)^About ",
                r"(?i)^FAQs?$",
            ),
        )
    text = _clean_block(block)
    return text or None


def _extract_about_objective(lines: list[str]) -> str | None:
    start = _find_line(lines, r"(?i)^About .+")
    if start is None:
        start = _find_line(lines, r"(?i)^Investment Objective$")
    if start is None:
        return None

    block = _slice_until(
        lines,
        start,
        stop_patterns=(
            r"(?i)^FAQs?$",
            r"(?i)^Other plans in the same fund$",
            r"(?i)^Looking to invest",
            r"(?i)^Home$",
            r"(?i)^GROWW$",
            r"(?i)^Contact Us$",
            r"(?i)^Fund management$",
        ),
    )

    # Keep only about / objective / benchmark / incorporation-ish scheme facts.
    keep_prefixes = (
        "about ",
        "investment objective",
        "fund benchmark",
        "scheme information",
        "fund house",
        "date of incorporation",
        "launch date",
        "the scheme seeks",
    )
    filtered: list[str] = []
    for i, line in enumerate(block):
        stripped = line.strip()
        if not stripped:
            continue
        lower = stripped.lower()
        if any(p.search(stripped) for p in PII_LINE_PATTERNS):
            continue
        if i == 0 or any(lower.startswith(p) for p in keep_prefixes):
            filtered.append(stripped)
            continue
        # Keep prose lines that follow About / Investment Objective headings.
        if filtered and not re.match(
            r"(?i)^(rank|total aum|phone|e-?mail|website|address|custodian|registrar|other plans)",
            stripped,
        ):
            # Stop at house contact / rank blocks.
            if re.match(r"(?i)^(rank \(total assets\)|total aum)$", stripped):
                break
            if len(stripped) > 40:
                filtered.append(stripped)
    text = _clean_block(filtered)
    return text or None


def _parse_faq_pairs(lines: list[str]) -> list[tuple[str, str]]:
    start = _find_line(lines, r"(?i)^FAQs?$")
    if start is None:
        return []
    body = _slice_until(
        lines,
        start + 1,
        stop_patterns=(
            r"(?i)^Looking to invest",
            r"(?i)^Home$",
            r"(?i)^GROWW$",
            r"(?i)^Contact Us$",
            r"(?i)^Mutual Funds$",
            r"(?i)^Vaishnavi Tech Park",
        ),
    )
    pairs: list[tuple[str, str]] = []
    question: str | None = None
    answer_parts: list[str] = []

    def flush() -> None:
        nonlocal question, answer_parts
        if question and answer_parts:
            pairs.append((question, " ".join(answer_parts).strip()))
        question = None
        answer_parts = []

    for line in body:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.endswith("?") or re.match(r"(?i)^(?:what|how|can i|why)\b", stripped):
            flush()
            question = stripped
            continue
        if question:
            answer_parts.append(stripped)
    flush()
    return pairs


def _faq_allowed(question: str) -> bool:
    q = question.lower()
    if any(re.search(p, q) for p in FAQ_DROP_PATTERNS):
        return False
    return any(re.search(p, q) for p in FAQ_KEEP_PATTERNS)


def _extract_faq_chunks(lines: list[str]) -> list[str]:
    texts: list[str] = []
    for question, answer in _parse_faq_pairs(lines):
        if not _faq_allowed(question):
            continue
        # Skip Groww product how-tos even if they mention SIP.
        if re.search(r"(?i)how to invest|log on to your groww", f"{question} {answer}"):
            continue
        text = _clean_block([f"Q: {question}", f"A: {answer}"])
        if text:
            texts.append(text)
    return texts


def _make_narrative_chunks(
    *,
    scheme_id: str,
    amc: str,
    scheme_name: str,
    source_url: str,
    fetched_at: str | None,
    section: str,
    text: str,
) -> list[Chunk]:
    parts = _split_long_text(text)
    return [
        Chunk(
            chunk_id=f"{scheme_id}::{section}::{i}",
            scheme_id=scheme_id,
            amc=amc,
            scheme_name=scheme_name,
            section=section,
            text=part,
            source_url=source_url,
            fetched_at=fetched_at,
        )
        for i, part in enumerate(parts)
    ]


def _tier_b_chunks(facts_doc: dict[str, Any], page_lines: list[str]) -> list[Chunk]:
    if not page_lines:
        return []

    scheme_id = facts_doc["scheme_id"]
    scheme_name = facts_doc["scheme_name"]
    amc = facts_doc["amc"]
    source_url = facts_doc["source_url"]
    fetched_at = facts_doc.get("fetched_at")

    chunks: list[Chunk] = []

    min_inv = _extract_minimum_investments(page_lines)
    if min_inv:
        chunks.extend(
            _make_narrative_chunks(
                scheme_id=scheme_id,
                amc=amc,
                scheme_name=scheme_name,
                source_url=source_url,
                fetched_at=fetched_at,
                section="minimum_investments",
                text=min_inv,
            )
        )

    exit_tax = _extract_exit_load_tax(page_lines)
    if exit_tax:
        chunks.extend(
            _make_narrative_chunks(
                scheme_id=scheme_id,
                amc=amc,
                scheme_name=scheme_name,
                source_url=source_url,
                fetched_at=fetched_at,
                section="exit_load_tax",
                text=exit_tax,
            )
        )

    about = _extract_about_objective(page_lines)
    if about:
        chunks.extend(
            _make_narrative_chunks(
                scheme_id=scheme_id,
                amc=amc,
                scheme_name=scheme_name,
                source_url=source_url,
                fetched_at=fetched_at,
                section="about_objective",
                text=about,
            )
        )

    for i, faq_text in enumerate(_extract_faq_chunks(page_lines)):
        chunks.append(
            Chunk(
                chunk_id=f"{scheme_id}::faq::{i}",
                scheme_id=scheme_id,
                amc=amc,
                scheme_name=scheme_name,
                section="faq",
                text=faq_text,
                source_url=source_url,
                fetched_at=fetched_at,
            )
        )

    return chunks


def chunk_scheme(
    scheme: Scheme | None = None,
    *,
    scheme_id: str | None = None,
    processed_dir: Path | None = None,
    chunks_dir: Path | None = None,
    write: bool = True,
) -> list[Chunk]:
    """Build Tier A + Tier B chunks for one scheme."""
    processed_dir = processed_dir or PROCESSED_DIR
    chunks_dir = chunks_dir or CHUNKS_DIR
    sid = scheme_id or (scheme.scheme_id if scheme else None)
    if not sid:
        raise ValueError("scheme or scheme_id is required")

    facts_doc = _load_facts(sid, processed_dir)
    if facts_doc.get("parse_status") not in (None, "ok"):
        logger.warning(
            "Chunking %s with parse_status=%s",
            sid,
            facts_doc.get("parse_status"),
        )

    page_lines = _load_page_lines(sid, processed_dir)
    chunks = _tier_a_chunks(facts_doc) + _tier_b_chunks(facts_doc, page_lines)

    if write:
        chunks_dir.mkdir(parents=True, exist_ok=True)
        out_path = chunks_dir / f"{sid}.jsonl"
        with out_path.open("w", encoding="utf-8") as handle:
            for chunk in chunks:
                handle.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")
        logger.info("Wrote %s chunks -> %s", len(chunks), out_path.relative_to(PROJECT_ROOT))

    return chunks


def chunk_all(
    schemes: list[Scheme] | None = None,
    *,
    processed_dir: Path | None = None,
    chunks_dir: Path | None = None,
    scheme_ids: list[str] | None = None,
) -> dict[str, list[Chunk]]:
    """Chunk all (or selected) schemes."""
    all_schemes = list(schemes) if schemes is not None else load_schemes()
    if scheme_ids:
        wanted = set(scheme_ids)
        all_schemes = [s for s in all_schemes if s.scheme_id in wanted]
        missing = wanted - {s.scheme_id for s in all_schemes}
        if missing:
            raise ValueError(f"Unknown scheme_id(s): {sorted(missing)}")

    results: dict[str, list[Chunk]] = {}
    for scheme in all_schemes:
        results[scheme.scheme_id] = chunk_scheme(
            scheme,
            processed_dir=processed_dir,
            chunks_dir=chunks_dir,
            write=True,
        )
    total = sum(len(v) for v in results.values())
    logger.info("Chunk complete: %s schemes, %s chunks", len(results), total)
    return results


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Chunk processed Groww facts into data/chunks/*.jsonl"
    )
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        help="Chunk only this scheme_id (repeatable). Default: all schemes.",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        chunk_all(scheme_ids=args.scheme_ids)
    except FileNotFoundError as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
