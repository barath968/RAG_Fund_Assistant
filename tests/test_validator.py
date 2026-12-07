"""Unit tests for P2 response validator contract."""

from __future__ import annotations

from src.rag.retriever import RetrievalHit
from src.rag.validator import (
    FOOTER_PREFIX,
    contains_banned_phrase,
    count_sentences,
    enforce_max_sentences,
    validate_factual_answer,
)


def _hit(**overrides) -> RetrievalHit:
    base = dict(
        chunk_id="hdfc-large-cap::expense_ratio::0",
        text="HDFC Large Cap Fund Direct Growth expense ratio (Direct Plan): 1%.",
        section="expense_ratio",
        scheme_id="hdfc-large-cap",
        source_url="https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
        fetched_at="2026-12-06T07:58:27+00:00",
        distance=0.08,
        score=0.92,
    )
    base.update(overrides)
    return RetrievalHit(**base)


def test_count_sentences_keeps_decimals_intact() -> None:
    text = "The expense ratio is 0.73%. The min SIP is ₹100."
    assert count_sentences(text) == 2


def test_enforce_max_three_sentences() -> None:
    text = "One. Two. Three. Four. Five."
    out = enforce_max_sentences(text, max_sentences=3)
    assert count_sentences(out) == 3
    assert out == "One. Two. Three."


def test_validate_adds_citation_and_footer() -> None:
    hits = [_hit()]
    draft = "The expense ratio for HDFC Large Cap Fund Direct Growth is 1%."
    result = validate_factual_answer(draft, hits, scheme_id="hdfc-large-cap")

    assert result.type == "answer"
    assert result.scheme_id == "hdfc-large-cap"
    assert (
        result.citation_url
        == "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth"
    )
    assert result.last_updated_from_sources == "2026-12-06"
    assert FOOTER_PREFIX in result.text
    assert "2026-12-06" in result.text
    # Footer is separate from the ≤3 sentence body.
    body = result.text.split(FOOTER_PREFIX)[0].strip()
    assert count_sentences(body) <= 3


def test_validate_truncates_long_draft() -> None:
    hits = [_hit()]
    draft = "First sentence. Second sentence. Third sentence. Fourth sentence."
    result = validate_factual_answer(draft, hits, scheme_id="hdfc-large-cap")
    body = result.text.split(FOOTER_PREFIX)[0].strip()
    assert count_sentences(body) == 3
    assert "Fourth" not in body


def test_validate_strips_inline_urls_then_sets_citation_field() -> None:
    hits = [_hit()]
    draft = (
        "The expense ratio is 1%. "
        "See https://example.com/not-allowed for more."
    )
    result = validate_factual_answer(draft, hits, scheme_id="hdfc-large-cap")
    assert result.type == "answer"
    assert "https://example.com" not in result.text
    assert result.citation_url.startswith("https://groww.in/mutual-funds/")


def test_banned_phrase_becomes_refusal() -> None:
    assert contains_banned_phrase("You should invest in this fund.")
    hits = [_hit()]
    result = validate_factual_answer(
        "You should invest in HDFC Large Cap for better returns.",
        hits,
        scheme_id="hdfc-large-cap",
    )
    assert result.type == "refusal"
    assert result.citation_url and "amfiindia.com" in result.citation_url
    assert result.last_updated_from_sources is None
    assert FOOTER_PREFIX not in result.text


def test_missing_groww_citation_refuses() -> None:
    hits = [
        _hit(source_url="https://example.com/not-groww"),
    ]
    result = validate_factual_answer(
        "The expense ratio is 1%.",
        hits,
        scheme_id="unknown-scheme-not-in-yaml",
    )
    assert result.type == "refusal"
