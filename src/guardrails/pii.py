"""P3 Task 1: PII Guard — hard refuse before retrieval/LLM."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Indian PAN: 5 letters + 4 digits + 1 letter (e.g. ABCDE1234F)
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)

# Aadhaar: 12 digits, often grouped 4-4-4
_AADHAAR_RE = re.compile(
    r"(?<!\d)(\d{4}[\s-]?\d{4}[\s-]?\d{4})(?!\d)"
)

# OTP-like: "OTP 123456" / "one time password is 482913"
_OTP_RE = re.compile(
    r"(?i)\b(?:otp|one[\s-]?time\s+pass(?:word|code)?)\b[\s:#-]*\d{4,8}\b"
    r"|\b\d{4,8}\b(?=\s*(?:is\s+)?(?:my\s+)?otp\b)"
)

# Email
_EMAIL_RE = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    re.I,
)

# Phone (IN-ish): +91 / 10-digit starting 6-9
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)"
)

# Folio / bank / demat account numbers (require an account-like keyword)
_ACCOUNT_RE = re.compile(
    r"(?i)\b(?:account|folio|demat|bank\s*(?:a/?c|account)|client\s*id)\b[^.\n]{0,40}\b\d{8,18}\b"
)


@dataclass(frozen=True)
class PIIFinding:
    kind: str
    match: str


def detect_pii(text: str) -> list[PIIFinding]:
    """Return PII findings in text (empty if clean)."""
    if not text:
        return []
    findings: list[PIIFinding] = []
    checks: list[tuple[str, re.Pattern[str]]] = [
        ("pan", _PAN_RE),
        ("aadhaar", _AADHAAR_RE),
        ("otp", _OTP_RE),
        ("email", _EMAIL_RE),
        ("phone", _PHONE_RE),
        ("account", _ACCOUNT_RE),
    ]
    for kind, pattern in checks:
        for match in pattern.finditer(text):
            findings.append(PIIFinding(kind=kind, match=match.group(0)))
    return findings


def contains_pii(text: str) -> bool:
    return bool(detect_pii(text))
