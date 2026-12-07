"""P3 Task 5: Full online path — PII → classify → refuse | resolve → RAG."""

from __future__ import annotations

import argparse

from src.common.config import load_schemes
from src.common.logging import get_logger
from src.guardrails.classifier import classify
from src.guardrails.pii import contains_pii
from src.guardrails.refusal import build_refusal
from src.rag.ask import ask_factual
from src.rag.generator import Generator
from src.rag.resolver import resolve_scheme
from src.rag.retriever import Retriever
from src.rag.schemas import AskResponse

logger = get_logger("faq_rag.pipeline")


def ask(
    question: str,
    *,
    scheme_id: str | None = None,
    retriever: Retriever | None = None,
    generator: Generator | None = None,
    allow_llm_classifier: bool = True,
) -> AskResponse:
    """
    Guarded ask path:

    PII Guard → Classifier → (Refusal | Scheme Resolver → Retriever → Generator → Validator)
    """
    text = (question or "").strip()
    if not text:
        return build_refusal("out_of_scope")

    # 1) Hard PII refuse — no retrieval / LLM.
    if contains_pii(text):
        logger.info("PII detected — hard refuse")
        return build_refusal("pii_or_account")

    # 2) Classify intent (rule-first; optional LLM only if enabled).
    classification = classify(text, allow_llm_fallback=allow_llm_classifier)
    logger.info(
        "classified label=%s confidence=%s reason=%s llm=%s",
        classification.label,
        classification.confidence,
        classification.reason,
        classification.used_llm,
    )

    if classification.label == "pii_or_account":
        return build_refusal("pii_or_account")

    if classification.label == "advisory":
        return build_refusal("advisory")

    if classification.label == "out_of_scope":
        return build_refusal("out_of_scope")

    # Resolve scheme for factual + performance (performance may need Groww redirect).
    resolved_id = (scheme_id or "").strip() or None
    matched_name = None
    if not resolved_id:
        resolved = resolve_scheme(text)
        resolved_id = resolved.scheme_id
        matched_name = resolved.matched_name
        logger.info(
            "resolve scheme_id=%s confidence=%s reason=%s",
            resolved_id,
            resolved.confidence,
            resolved.reason,
        )

    groww_url = None
    if resolved_id:
        for scheme in load_schemes():
            if scheme.scheme_id == resolved_id:
                groww_url = scheme.url
                matched_name = matched_name or scheme.name
                break

    if classification.label == "performance":
        # No return math — redirect with a single link.
        if not resolved_id:
            return build_refusal("performance")
        return build_refusal("performance", scheme_id=resolved_id, groww_url=groww_url)

    # factual
    if not resolved_id:
        return build_refusal("out_of_scope")

    return ask_factual(
        text,
        resolved_id,
        retriever=retriever,
        generator=generator,
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Guarded ask: PII → classify → refuse | resolve → RAG"
    )
    parser.add_argument("question", help="User question")
    parser.add_argument(
        "--scheme-id",
        default=None,
        help="Optional scheme_id override (skips resolver)",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON response")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        response = ask(args.question, scheme_id=args.scheme_id)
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
