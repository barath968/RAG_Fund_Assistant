"""P2 Task 6: Thin factual ask orchestration (retrieve → generate → validate)."""

from __future__ import annotations

import argparse

from src.common.config import load_schemes
from src.common.logging import get_logger
from src.rag.generator import Generator
from src.rag.retriever import Retriever
from src.rag.schemas import AskRequest, AskResponse
from src.rag.validator import validate_factual_answer

logger = get_logger("faq_rag.ask")


def ask_factual(
    question: str,
    scheme_id: str,
    *,
    retriever: Retriever | None = None,
    generator: Generator | None = None,
) -> AskResponse:
    """
    Answer a factual question for a known scheme_id (pre-guardrails path).

    Flow: retrieve → generate (Groq) → validate (≤3 sentences, citation, footer).
    """
    req = AskRequest(question=question, scheme_id=scheme_id)
    known = {s.scheme_id for s in load_schemes()}
    if req.scheme_id not in known:
        return AskResponse(
            type="refusal",
            text=(
                "I can only answer factual questions for schemes in the configured "
                "Groww corpus. This scheme_id is out of scope."
            ),
            citation_url="https://www.amfiindia.com/investor-corner",
            last_updated_from_sources=None,
            scheme_id=req.scheme_id,
            kind="out_of_scope",
        )

    retriever = retriever or Retriever()
    generator = generator or Generator()

    hits = retriever.retrieve(req.question, req.scheme_id)
    logger.info(
        "ask_factual scheme=%s hits=%s",
        req.scheme_id,
        len(hits),
    )
    draft = generator.generate(req.question, hits, scheme_id=req.scheme_id)
    return validate_factual_answer(
        draft.text,
        hits,
        scheme_id=req.scheme_id,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ask a factual mutual-fund question (retrieve → Groq → validate)"
    )
    parser.add_argument("question", help="Factual question")
    parser.add_argument("--scheme-id", required=True, help="Configured scheme_id")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print AskResponse as JSON",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        response = ask_factual(args.question, args.scheme_id)
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 1

    if args.json:
        print(response.model_dump_json(indent=2))
    else:
        print(f"type      : {response.type}")
        print(f"scheme_id : {response.scheme_id}")
        print(f"citation  : {response.citation_url}")
        print(f"updated   : {response.last_updated_from_sources}")
        print("-" * 72)
        print(response.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
