"""P2 Task 5: Request/response models for factual RAG answers."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, HttpUrl


class AskRequest(BaseModel):
    """Incoming ask. scheme_id optional when P3 resolver can infer it."""

    question: str = Field(..., min_length=1)
    scheme_id: Optional[str] = None
    thread_id: Optional[str] = None


class AskResponse(BaseModel):
    """Validated answer or refusal contract from architecture §6.3."""

    type: Literal["answer", "refusal"]
    text: str
    citation_url: Optional[str] = None
    last_updated_from_sources: Optional[str] = None
    scheme_id: Optional[str] = None
    # UI / routing hint: factual | advisory | performance | pii_or_account | out_of_scope
    kind: Optional[str] = None


# HttpUrl kept available for stricter API layers later.
CitationUrl = HttpUrl
