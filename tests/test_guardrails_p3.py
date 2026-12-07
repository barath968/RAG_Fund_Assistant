"""P3 guardrail tests: PII, classifier, resolver, refusal, ask() routing."""

from __future__ import annotations

from src.guardrails.classifier import classify_rules
from src.guardrails.pii import contains_pii, detect_pii
from src.guardrails.pipeline import ask
from src.guardrails.refusal import AMFI_URL, SEBI_URL, build_refusal
from src.rag.generator import GenerationResult
from src.rag.resolver import resolve_scheme
from src.rag.retriever import RetrievalHit


class _FakeGenerator:
    def generate(self, question, hits, *, scheme_id=None):
        fact = "1%"
        if hits:
            # Prefer expense ratio text when present.
            for hit in hits:
                if "expense ratio" in hit.text.lower() or hit.section == "expense_ratio":
                    return GenerationResult(
                        text=f"The expense ratio is taken from Groww evidence: {hit.text}",
                        model="fake",
                        used_llm=False,
                        scheme_id=scheme_id or "",
                        evidence_count=len(hits),
                    )
        return GenerationResult(
            text=f"The factual answer for {scheme_id} is {fact}.",
            model="fake",
            used_llm=False,
            scheme_id=scheme_id or "",
            evidence_count=len(hits),
        )


def test_pii_pan_and_email_detected() -> None:
    assert contains_pii("My PAN is ABCDE1234F")
    assert contains_pii("email me at user@example.com")
    assert detect_pii("OTP 482913")
    assert not contains_pii("What is the expense ratio of HDFC Mid Cap?")


def test_classifier_advisory_and_comparison() -> None:
    assert classify_rules("Should I invest in HDFC Mid Cap?").label == "advisory"
    assert classify_rules("Which fund is better, HDFC or ICICI?").label == "advisory"


def test_classifier_performance() -> None:
    assert classify_rules("What is the 3Y CAGR of HDFC Mid Cap?").label == "performance"
    assert (
        classify_rules("How has ICICI Large Cap performed?").label == "performance"
    )


def test_classifier_factual() -> None:
    assert (
        classify_rules(
            "What is the expense ratio of HDFC Large Cap Fund Direct Growth?"
        ).label
        == "factual"
    )
    assert classify_rules("What is the exit load for ICICI Mid Cap?").label == "factual"


def test_resolver_hdfc_and_icici() -> None:
    hdfc = resolve_scheme("expense ratio of HDFC Large Cap Fund Direct Growth")
    assert hdfc.scheme_id == "hdfc-large-cap"
    icici = resolve_scheme("minimum SIP for ICICI Prudential Small Cap Fund")
    assert icici.scheme_id == "icici-small-cap"


def test_resolver_ambiguous_mid_cap_without_amc() -> None:
    result = resolve_scheme("What is the expense ratio of the mid cap fund?")
    assert result.scheme_id is None


def test_refusal_templates() -> None:
    adv = build_refusal("advisory")
    assert adv.type == "refusal"
    assert adv.citation_url == AMFI_URL
    perf = build_refusal("performance")
    assert perf.citation_url == SEBI_URL
    pii = build_refusal("pii_or_account")
    assert "PAN" in pii.text or "personal" in pii.text.lower()


def test_ask_advisory_never_answers_as_factual() -> None:
    resp = ask("Should I invest in HDFC Mid Cap Fund?", allow_llm_classifier=False)
    assert resp.type == "refusal"
    assert resp.citation_url == AMFI_URL
    assert resp.last_updated_from_sources is None


def test_ask_which_fund_better_refusal() -> None:
    resp = ask("Which fund is better HDFC or ICICI?", allow_llm_classifier=False)
    assert resp.type == "refusal"


def test_ask_performance_redirect_no_return_math() -> None:
    resp = ask(
        "What is the 3 year return of HDFC Mid Cap Fund Direct Growth?",
        allow_llm_classifier=False,
    )
    assert resp.type == "refusal"
    assert "do not calculate" in resp.text.lower() or "performance" in resp.text.lower()
    assert resp.citation_url
    assert "cagr" not in resp.text.lower()
    # Prefer Groww redirect when scheme resolves.
    assert "groww.in" in resp.citation_url


def test_ask_pii_hard_refuse() -> None:
    resp = ask("What is the expense ratio? My PAN is ABCDE1234F", allow_llm_classifier=False)
    assert resp.type == "refusal"
    assert resp.citation_url == AMFI_URL
    assert "personal" in resp.text.lower() or "PAN" in resp.text


def test_ask_out_of_scope_unknown_scheme() -> None:
    resp = ask(
        "What is the expense ratio of SBI Bluechip Fund?",
        allow_llm_classifier=False,
    )
    assert resp.type == "refusal"
    assert resp.citation_url == AMFI_URL


def test_ask_factual_hdfc_and_icici_answer_path(monkeypatch) -> None:
    # Avoid live Groq; keep real retriever/Chroma.
    monkeypatch.setattr("src.rag.ask.Generator", _FakeGenerator)
    monkeypatch.setattr("src.guardrails.pipeline.Generator", _FakeGenerator)

    hdfc = ask(
        "What is the expense ratio of HDFC Large Cap Fund Direct Growth?",
        allow_llm_classifier=False,
    )
    assert hdfc.type == "answer"
    assert hdfc.scheme_id == "hdfc-large-cap"
    assert hdfc.citation_url and "hdfc-large-cap" in hdfc.citation_url
    assert hdfc.last_updated_from_sources
    assert "Last updated from sources:" in hdfc.text

    icici = ask(
        "What is the exit load of ICICI Prudential Mid Cap Direct Plan Growth?",
        allow_llm_classifier=False,
    )
    assert icici.type == "answer"
    assert icici.scheme_id == "icici-mid-cap"
    assert icici.citation_url and "groww.in" in icici.citation_url
