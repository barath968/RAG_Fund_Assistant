"""RAG retrieve / generate / validate components."""

__all__ = [
    "RetrievalHit",
    "Retriever",
    "retrieve",
    "resolve_preferred_sections",
    "SYSTEM_PROMPT",
    "build_messages",
    "build_user_prompt",
    "Generator",
    "GenerationResult",
    "generate_answer",
    "AskRequest",
    "AskResponse",
    "validate_factual_answer",
    "ask_factual",
]


def __getattr__(name: str):
    if name in {
        "RetrievalHit",
        "Retriever",
        "retrieve",
        "resolve_preferred_sections",
    }:
        from src.rag import retriever as mod

        return getattr(mod, name)
    if name in {"SYSTEM_PROMPT", "build_messages", "build_user_prompt"}:
        from src.rag import prompts as mod

        return getattr(mod, name)
    if name in {"Generator", "GenerationResult", "generate_answer"}:
        from src.rag import generator as mod

        return getattr(mod, name)
    if name in {"AskRequest", "AskResponse"}:
        from src.rag import schemas as mod

        return getattr(mod, name)
    if name == "validate_factual_answer":
        from src.rag import validator as mod

        return getattr(mod, name)
    if name == "ask_factual":
        from src.rag import ask as mod

        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
