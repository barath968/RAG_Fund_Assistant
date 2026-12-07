"""P2 Task 2: Facts-only grounded prompts for the Groq generator."""

from __future__ import annotations

from typing import Sequence

from src.rag.retriever import RetrievalHit

# Keep prompts compact for Groq TPM limits (8K TPM on openai/gpt-oss-120b).
EVIDENCE_MAX_CHARS = 350
EVIDENCE_MAX_CHUNKS = 3

SYSTEM_PROMPT = """Facts-only mutual fund FAQ assistant (Groww corpus).

Rules:
1. Use ONLY the Evidence. No outside knowledge.
2. At most 3 short sentences.
3. Objective facts only (expense ratio, exit load, min SIP, lock-in, riskometer, benchmark, AUM/NAV, tax/stamp when present).
4. No advice, buy/sell/hold, suitability, or fund comparisons.
5. No return/CAGR/performance math or invention.
6. If Evidence lacks the fact, reply exactly: I cannot confirm that from the available Groww scheme information.
7. No PII requests. No citation URLs or Last-updated footer (added elsewhere).
Facts-only. No investment advice.
"""


def _truncate(text: str, max_chars: int = EVIDENCE_MAX_CHARS) -> str:
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def format_evidence(hits: Sequence[RetrievalHit] | Sequence[dict]) -> str:
    """Render retrieved chunks as numbered evidence blocks for the user prompt."""
    if not hits:
        return "(No evidence chunks retrieved.)"

    blocks: list[str] = []
    for i, hit in enumerate(hits[:EVIDENCE_MAX_CHUNKS], start=1):
        if isinstance(hit, RetrievalHit):
            section = hit.section
            text = hit.text.strip()
            scheme_id = hit.scheme_id
        else:
            section = str(hit.get("section") or "")
            text = str(hit.get("text") or "").strip()
            scheme_id = str(hit.get("scheme_id") or "")
        if not text:
            continue
        header = f"[{i}] section={section}"
        if scheme_id:
            header += f" scheme_id={scheme_id}"
        blocks.append(f"{header}\n{_truncate(text)}")
    return "\n\n".join(blocks) if blocks else "(No evidence chunks retrieved.)"


def build_user_prompt(
    question: str,
    hits: Sequence[RetrievalHit] | Sequence[dict],
    *,
    scheme_id: str | None = None,
) -> str:
    """Build the grounded user message: question + evidence only."""
    q = (question or "").strip()
    scheme_line = f"Scheme ID: {scheme_id}\n" if scheme_id else ""
    evidence = format_evidence(hits)
    return (
        f"{scheme_line}"
        f"Question: {q}\n\n"
        f"Evidence (from Groww scheme corpus):\n{evidence}\n\n"
        "Answer the Question using only the Evidence above. "
        "At most 3 sentences. Facts only."
    )


def build_messages(
    question: str,
    hits: Sequence[RetrievalHit] | Sequence[dict],
    *,
    scheme_id: str | None = None,
) -> list[dict[str, str]]:
    """Return OpenAI/Groq-compatible chat messages."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_user_prompt(question, hits, scheme_id=scheme_id),
        },
    ]
