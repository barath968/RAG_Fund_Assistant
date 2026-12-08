"""Unit tests for CORS origin parsing (deploy split)."""

from src.common.config import parse_cors_origins


def test_parse_cors_origins_empty() -> None:
    assert parse_cors_origins(None) == ()
    assert parse_cors_origins("") == ()
    assert parse_cors_origins("   ") == ()


def test_parse_cors_origins_list() -> None:
    assert parse_cors_origins("https://a.vercel.app") == ("https://a.vercel.app",)
    assert parse_cors_origins(
        "https://a.vercel.app, http://localhost:3000 , "
    ) == ("https://a.vercel.app", "http://localhost:3000")


def test_parse_cors_origins_strips_quotes_and_slash() -> None:
    assert parse_cors_origins('"https://a.vercel.app/"') == ("https://a.vercel.app",)
    assert parse_cors_origins("'https://b.vercel.app/'") == ("https://b.vercel.app",)
