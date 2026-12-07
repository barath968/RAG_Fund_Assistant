"""P0 exit check: schemes.yaml loads with required fields."""

from src.common.config import load_schemes


def test_load_schemes_returns_ten_entries():
    schemes = load_schemes()
    assert len(schemes) == 10


def test_each_scheme_has_required_fields():
    schemes = load_schemes()
    for scheme in schemes:
        assert scheme.scheme_id
        assert scheme.name
        assert scheme.url.startswith("https://groww.in/mutual-funds/")
        assert scheme.amc in {"hdfc", "icici"}


def test_scheme_ids_are_unique():
    schemes = load_schemes()
    ids = [s.scheme_id for s in schemes]
    assert len(ids) == len(set(ids))
