"""App-facing schemas (re-export P2 RAG models)."""

from src.rag.schemas import AskRequest, AskResponse

__all__ = ["AskRequest", "AskResponse"]
