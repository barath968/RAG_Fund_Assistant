"""P3 Task 3: Map free-text fund mentions to one configured scheme_id."""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.common.config import Scheme, load_schemes
from src.common.logging import get_logger

logger = get_logger("faq_rag.resolver")


@dataclass(frozen=True)
class ResolveResult:
    scheme_id: str | None
    matched_name: str | None
    confidence: str  # high | medium | low | none
    reason: str


def _norm(text: str) -> str:
    text = text.lower()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9\s]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _scheme_aliases(scheme: Scheme) -> set[str]:
    """Build lookup aliases for a scheme."""
    aliases: set[str] = set()
    name = _norm(scheme.name)
    sid = _norm(scheme.scheme_id.replace("-", " "))
    aliases.add(name)
    aliases.add(sid)
    aliases.add(_norm(scheme.scheme_id))

    # Drop common suffixes for looser matching.
    short = name
    for suffix in (
        " direct growth",
        " direct plan growth",
        " fund direct growth",
        " fund direct plan growth",
    ):
        if short.endswith(suffix):
            short = short[: -len(suffix)].strip()
            aliases.add(short)

    # AMC + category phrases.
    amc = scheme.amc.lower()
    cat = _norm(scheme.category)
    if cat:
        aliases.add(f"{amc} {cat}")
        aliases.add(f"{amc} {cat} fund")
        if "silver" in cat:
            aliases.add(f"{amc} silver")
            aliases.add(f"{amc} silver etf")
            aliases.add(f"{amc} silver etf fof")

    # Common spoken forms.
    if amc == "icici":
        aliases.add(f"icici prudential {cat}")
        aliases.add(f"icici prudential {cat} fund")
    if amc == "hdfc" and cat:
        aliases.add(f"hdfc {cat}")
        aliases.add(f"hdfc {cat} fund")

    return {a for a in aliases if a}


def resolve_scheme(question: str, schemes: list[Scheme] | None = None) -> ResolveResult:
    """
    Resolve question text to exactly one scheme_id.

    Returns scheme_id=None when zero or multiple candidates match.
    """
    text = _norm(question or "")
    if not text:
        return ResolveResult(None, None, "none", "empty question")

    all_schemes = schemes if schemes is not None else load_schemes()

    # 1) Exact scheme_id token (kebab or spaced).
    for scheme in all_schemes:
        sid = scheme.scheme_id.lower()
        if sid in text.replace(" ", "-") or _norm(sid) in text:
            # Prefer explicit id mention.
            if sid in question.lower() or _norm(sid) in text:
                return ResolveResult(scheme.scheme_id, scheme.name, "high", "scheme_id mention")

    # 2) Alias containment (longest alias wins per scheme; then unique scheme).
    scored: list[tuple[int, Scheme, str]] = []
    for scheme in all_schemes:
        best_alias = ""
        for alias in _scheme_aliases(scheme):
            if alias and alias in text and len(alias) >= len(best_alias):
                best_alias = alias
        if best_alias:
            scored.append((len(best_alias), scheme, best_alias))

    if not scored:
        return ResolveResult(None, None, "none", "no scheme alias matched")

    scored.sort(key=lambda x: x[0], reverse=True)
    best_len = scored[0][0]
    top = [row for row in scored if row[0] == best_len]
    # If several schemes share the same best alias length, keep only unique ids.
    unique_ids = {row[1].scheme_id for row in top}
    if len(unique_ids) == 1:
        scheme = top[0][1]
        conf = "high" if best_len >= 12 else "medium"
        return ResolveResult(scheme.scheme_id, scheme.name, conf, f"alias:{top[0][2]}")

    # Ambiguous (e.g. only "mid cap" without AMC).
    return ResolveResult(
        None,
        None,
        "none",
        f"ambiguous matches: {sorted(unique_ids)}",
    )
