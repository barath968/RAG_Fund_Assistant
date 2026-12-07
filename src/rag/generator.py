"""P2 Task 3: Groq grounded generation from retrieved evidence only."""

from __future__ import annotations

import argparse
import os
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Any, Sequence

from src.common.config import get_settings, load_schemes
from src.common.logging import get_logger
from src.rag.prompts import SYSTEM_PROMPT, build_messages, build_user_prompt
from src.rag.retriever import RetrievalHit, Retriever

logger = get_logger("faq_rag.generator")

# Groq model + limits to respect: 30 RPM, 1K RPD, 8K TPM, 200K TPD.
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_TEMPERATURE = 0.1
# ≤3 short sentences → keep completion tiny under 8K TPM.
DEFAULT_MAX_TOKENS = 120
INSUFFICIENT_EVIDENCE_REPLY = (
    "I cannot confirm that from the available Groww scheme information."
)


@dataclass(frozen=True)
class GenerationResult:
    text: str
    model: str
    used_llm: bool
    scheme_id: str
    evidence_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _resolve_model(model: str | None = None) -> str:
    return (
        model
        or os.getenv("GROQ_MODEL")
        or DEFAULT_GROQ_MODEL
    ).strip()


@lru_cache(maxsize=1)
def _get_groq_client(api_key: str):
    from groq import Groq

    return Groq(api_key=api_key)


class Generator:
    """Low-temperature Groq generator grounded on retrieval hits only."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.groq_api_key).strip()
        self.model = _resolve_model(model)
        self.temperature = temperature
        self.max_tokens = max_tokens

    def generate(
        self,
        question: str,
        hits: Sequence[RetrievalHit] | Sequence[dict],
        *,
        scheme_id: str | None = None,
    ) -> GenerationResult:
        """
        Generate a draft factual answer from retrieved chunk text only.

        Citation URL and last-updated footer are NOT added here (validator/P2 later).
        """
        question = (question or "").strip()
        if not question:
            raise ValueError("question must be non-empty")

        evidence_count = len(list(hits)) if hits is not None else 0
        sid = (scheme_id or "").strip()

        if evidence_count == 0:
            logger.info("No evidence for scheme=%s — skipping LLM", sid or "-")
            return GenerationResult(
                text=INSUFFICIENT_EVIDENCE_REPLY,
                model=self.model,
                used_llm=False,
                scheme_id=sid,
                evidence_count=0,
            )

        if not self.api_key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. Add it to .env or the environment."
            )

        # Cap evidence passed to the LLM (retriever already keeps top 3).
        evidence = list(hits)[:3]
        messages = build_messages(question, evidence, scheme_id=sid or None)
        client = _get_groq_client(self.api_key)
        logger.info(
            "Groq generate model=%s temp=%s max_tokens=%s evidence=%s scheme=%s",
            self.model,
            self.temperature,
            self.max_tokens,
            len(evidence),
            sid or "-",
        )
        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )
        choice = response.choices[0].message.content if response.choices else None
        text = (choice or "").strip() or INSUFFICIENT_EVIDENCE_REPLY
        return GenerationResult(
            text=text,
            model=self.model,
            used_llm=True,
            scheme_id=sid,
            evidence_count=evidence_count,
        )


def generate_answer(
    question: str,
    hits: Sequence[RetrievalHit] | Sequence[dict],
    *,
    scheme_id: str | None = None,
    **kwargs: Any,
) -> GenerationResult:
    """Module-level helper."""
    return Generator(**kwargs).generate(question, hits, scheme_id=scheme_id)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Retrieve + generate a facts-only draft answer via Groq"
    )
    parser.add_argument("question", help="Factual question")
    parser.add_argument(
        "--scheme-id",
        required=True,
        help="Scheme id to retrieve against (schemes.yaml)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"Groq model id (default: env GROQ_MODEL or {DEFAULT_GROQ_MODEL})",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=DEFAULT_TEMPERATURE,
        help=f"Sampling temperature (default: {DEFAULT_TEMPERATURE})",
    )
    parser.add_argument(
        "--show-prompt",
        action="store_true",
        help="Print system/user prompt instead of calling Groq",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    known = {s.scheme_id for s in load_schemes()}
    if args.scheme_id not in known:
        logger.error("Unknown scheme_id %r. Known: %s", args.scheme_id, sorted(known))
        return 1

    hits = Retriever().retrieve(args.question, args.scheme_id)
    print(f"scheme_id : {args.scheme_id}")
    print(f"evidence  : {len(hits)} chunk(s)")
    for i, hit in enumerate(hits, start=1):
        print(f"  [{i}] {hit.section} dist={hit.distance:.4f} :: {hit.text[:90]}...")
    print("-" * 72)

    if args.show_prompt:
        print("SYSTEM:")
        print(SYSTEM_PROMPT)
        print("-" * 72)
        print("USER:")
        print(build_user_prompt(args.question, hits, scheme_id=args.scheme_id))
        return 0

    try:
        result = Generator(
            model=args.model,
            temperature=args.temperature,
        ).generate(args.question, hits, scheme_id=args.scheme_id)
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 1

    print(f"model     : {result.model}")
    print(f"used_llm  : {result.used_llm}")
    print(f"answer    : {result.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
