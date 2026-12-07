"""Online guardrails: PII, classification, refusals, guarded ask pipeline."""

__all__ = ["ask", "contains_pii", "classify", "build_refusal"]


def __getattr__(name: str):
    if name == "ask":
        from src.guardrails.pipeline import ask

        return ask
    if name == "contains_pii":
        from src.guardrails.pii import contains_pii

        return contains_pii
    if name == "classify":
        from src.guardrails.classifier import classify

        return classify
    if name == "build_refusal":
        from src.guardrails.refusal import build_refusal

        return build_refusal
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
