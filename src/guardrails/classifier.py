"""P3 Task 2: Rule-first query classifier (optional Groq only when uncertain)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Literal

from src.common.logging import get_logger

logger = get_logger("faq_rag.classifier")

QueryClass = Literal[
    "factual",
    "advisory",
    "performance",
    "pii_or_account",
    "out_of_scope",
]

CLASS_LABELS: tuple[QueryClass, ...] = (
    "factual",
    "advisory",
    "performance",
    "pii_or_account",
    "out_of_scope",
)


@dataclass(frozen=True)
class Classification:
    label: QueryClass
    confidence: str  # "high" | "medium" | "low"
    reason: str
    used_llm: bool = False


_ADVISORY_RE = re.compile(
    r"(?i)\b("
    r"should\s+i\s+invest|should\s+i\s+buy|should\s+i\s+sell|"
    r"which\s+fund\s+is\s+better|which\s+(?:one|fund)\s+should|"
    r"better\s+fund|best\s+fund|recommend|recommendation|"
    r"is\s+it\s+(?:good|safe)\s+to\s+invest|good\s+to\s+invest|"
    r"buy\s+or\s+sell|worth\s+investing|suitable\s+for\s+me|"
    r"investment\s+advice|portfolio\s+advice"
    r")\b"
)

_PERFORMANCE_RE = re.compile(
    r"(?i)\b("
    r"cagr|returns?|performance|performed|"
    r"how\s+has\b.{0,40}\bperformed|"
    r"past\s+returns?|historic(?:al)?\s+returns?|"
    r"(?:1|3|5)\s*(?:y|yr|year)s?\s+returns?|"
    r"annualised\s+returns?|absolute\s+returns?"
    r")\b"
)

_FACTUAL_RE = re.compile(
    r"(?i)\b("
    r"expense\s*ratio|exit\s*load|min(?:imum)?\s+sip|sip\s+amount|"
    r"lock[\s-]?in|riskometer|risk\s*(?:level|rating)|benchmark|"
    r"fund\s*size|\baum\b|assets?\s+under\s+management|"
    r"\bnav\b|net\s+asset\s+value|stamp\s*duty|tax\s+implication|"
    r"\bisin\b|fund\s*managers?|min(?:imum)?\s+lumpsum|"
    r"investment\s+objective"
    r")\b"
)

_PII_HINT_RE = re.compile(
    r"(?i)\b("
    r"\bpan\b|aadhaar|aadhar|otp|folio\s*number|account\s*number|"
    r"demat|my\s+email|phone\s*number|mobile\s*number"
    r")\b"
)

_MF_HINT_RE = re.compile(
    r"(?i)\b("
    r"mutual\s+fund|groww|hdfc|icici|scheme|sip|expense|exit\s*load|"
    r"riskometer|benchmark|aum|nav|fund"
    r")\b"
)

_OUT_OF_SCOPE_RE = re.compile(
    r"(?i)\b("
    r"weather|cricket|recipe|python\s+code|bitcoin|crypto\s+trading|"
    r"stock\s+tips?|movie|joke"
    r")\b"
)


def classify_rules(question: str) -> Classification:
    """Rule-first classification. Fail closed toward refusal on advisory ambiguity."""
    text = (question or "").strip()
    if not text:
        return Classification("out_of_scope", "high", "empty question")

    if _PII_HINT_RE.search(text):
        return Classification("pii_or_account", "high", "pii keyword")

    if _ADVISORY_RE.search(text):
        return Classification("advisory", "high", "advisory pattern")

    if _PERFORMANCE_RE.search(text):
        # Performance wins over generic factual if both appear.
        return Classification("performance", "high", "performance pattern")

    if _OUT_OF_SCOPE_RE.search(text) and not _FACTUAL_RE.search(text):
        return Classification("out_of_scope", "high", "unrelated topic")

    if _FACTUAL_RE.search(text):
        return Classification("factual", "high", "factual scheme field")

    if _MF_HINT_RE.search(text):
        # Mentions funds but no clear factual field → fail closed (advisory-ish).
        return Classification(
            "advisory",
            "medium",
            "fund-related but not a clear factual ask; fail closed",
        )

    return Classification("out_of_scope", "medium", "no mutual-fund factual signal")


def _classify_with_llm(question: str) -> Classification | None:
    """Optional Groq fallback when ENABLE_CLASSIFIER_LLM=1 and API key is set."""
    if os.getenv("ENABLE_CLASSIFIER_LLM", "").strip() not in {"1", "true", "True"}:
        return None
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        return None

    try:
        from groq import Groq

        from src.rag.generator import DEFAULT_GROQ_MODEL, _resolve_model

        model = _resolve_model(None)
        client = Groq(api_key=api_key)
        prompt = (
            "Classify the user question into exactly one label: "
            "factual, advisory, performance, pii_or_account, out_of_scope.\n"
            "Reply with only the label.\n\n"
            f"Question: {question}"
        )
        resp = client.chat.completions.create(
            model=model or DEFAULT_GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=8,
        )
        raw = (resp.choices[0].message.content or "").strip().lower()
        for label in CLASS_LABELS:
            if label in raw:
                return Classification(label, "medium", "llm fallback", used_llm=True)
    except Exception as exc:  # noqa: BLE001 - fail closed to rules
        logger.warning("Classifier LLM fallback failed: %s", exc)
    return None


def classify(question: str, *, allow_llm_fallback: bool = True) -> Classification:
    """
    Classify query. Uses rules first; optional Groq only when rules are uncertain
    and ENABLE_CLASSIFIER_LLM is enabled. Ambiguity fails closed toward refusal.
    """
    result = classify_rules(question)
    if result.confidence == "high":
        return result
    if allow_llm_fallback and result.confidence in {"medium", "low"}:
        llm = _classify_with_llm(question)
        if llm is not None:
            # Still fail closed if LLM says factual but rules were uncertain & fund-related.
            if llm.label == "factual" and result.label in {"advisory", "out_of_scope"}:
                if result.label == "advisory":
                    return Classification(
                        "advisory",
                        "medium",
                        "llm said factual but rules uncertain; fail closed",
                        used_llm=True,
                    )
            return llm
    # Uncertain without LLM → keep fail-closed rule label.
    return result
