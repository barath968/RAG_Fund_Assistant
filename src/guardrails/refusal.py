"""P3 Task 4: Refusal templates (facts-only + one educational link)."""

from __future__ import annotations

from src.rag.schemas import AskResponse

AMFI_URL = "https://www.amfiindia.com/investor-corner"
SEBI_URL = "https://www.sebi.gov.in/investor-education.html"

TEMPLATES: dict[str, tuple[str, str]] = {
    "advisory": (
        "I can only share factual scheme information from Groww, not investment advice "
        "or fund recommendations. For investor education, see AMFI resources.",
        AMFI_URL,
    ),
    "performance": (
        "I do not calculate or report fund returns or performance. "
        "Please check the scheme page on Groww for published performance figures. "
        "For investor education, see SEBI resources.",
        SEBI_URL,
    ),
    "pii_or_account": (
        "I cannot accept or process personal or account information such as PAN, "
        "Aadhaar, OTP, email, phone, or folio/account numbers. "
        "Ask a factual scheme question without personal data. "
        "For investor education, see AMFI resources.",
        AMFI_URL,
    ),
    "out_of_scope": (
        "That request is outside the scope of this facts-only Groww FAQ assistant "
        "(configured HDFC and ICICI schemes only). "
        "For investor education, see AMFI resources.",
        AMFI_URL,
    ),
}


def build_refusal(
    kind: str,
    *,
    scheme_id: str | None = None,
    groww_url: str | None = None,
) -> AskResponse:
    """
    Build a refusal AskResponse.

    For performance refusals, if a Groww scheme URL is known, use that single link
    as the redirect citation; otherwise use the educational SEBI/AMFI link.
    """
    text, default_url = TEMPLATES.get(kind, TEMPLATES["out_of_scope"])
    citation = default_url

    if kind == "performance" and groww_url:
        text = (
            "I do not calculate or report fund returns or performance. "
            "Please check the scheme details on Groww for published figures. "
            "Facts-only. No investment advice."
        )
        citation = groww_url

    return AskResponse(
        type="refusal",
        text=text,
        citation_url=citation,
        last_updated_from_sources=None,
        scheme_id=scheme_id,
        kind=kind if kind in TEMPLATES else "out_of_scope",
    )
