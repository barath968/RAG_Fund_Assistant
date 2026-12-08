"""Application settings and scheme corpus loading."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# FAQ_RAG/ (repo root)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCHEMES_PATH = PROJECT_ROOT / "src" / "config" / "schemes.yaml"

REQUIRED_SCHEME_KEYS = ("scheme_id", "name", "url", "amc")


@dataclass(frozen=True)
class Scheme:
    scheme_id: str
    name: str
    amc: str
    url: str
    category: str = ""


@dataclass(frozen=True)
class Settings:
    project_root: Path
    groq_api_key: str
    chroma_path: Path
    embedding_model: str
    schemes_path: Path
    cors_origins: tuple[str, ...]


def parse_cors_origins(raw: str | None) -> tuple[str, ...]:
    """Parse comma-separated CORS origins; empty/whitespace → no CORS middleware.

    Strips whitespace, surrounding quotes, and trailing slashes so dashboard
    paste mistakes (e.g. https://app.vercel.app/) still match browser Origin.
    """
    if not raw or not raw.strip():
        return ()
    origins: list[str] = []
    for part in raw.split(","):
        origin = part.strip().strip("\"'").rstrip("/")
        if origin:
            origins.append(origin)
    return tuple(origins)


def _validate_scheme(raw: dict[str, Any], index: int) -> Scheme:
    missing = [key for key in REQUIRED_SCHEME_KEYS if not raw.get(key)]
    if missing:
        raise ValueError(f"Scheme at index {index} missing required keys: {missing}")
    return Scheme(
        scheme_id=str(raw["scheme_id"]).strip(),
        name=str(raw["name"]).strip(),
        amc=str(raw["amc"]).strip().lower(),
        url=str(raw["url"]).strip(),
        category=str(raw.get("category", "")).strip(),
    )


def load_schemes(path: Path | None = None) -> list[Scheme]:
    """Load corpus schemes from YAML. Expects exactly the configured Groww list."""
    schemes_file = path or SCHEMES_PATH
    if not schemes_file.exists():
        raise FileNotFoundError(f"Schemes file not found: {schemes_file}")

    with schemes_file.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    raw_schemes = data.get("schemes")
    if not isinstance(raw_schemes, list) or not raw_schemes:
        raise ValueError(f"No schemes found in {schemes_file}")

    schemes = [_validate_scheme(item, i) for i, item in enumerate(raw_schemes)]
    return schemes


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load environment settings (reads .env if present)."""
    load_dotenv(PROJECT_ROOT / ".env")

    chroma_raw = os.getenv("CHROMA_PATH", "data/chroma")
    chroma_path = Path(chroma_raw)
    if not chroma_path.is_absolute():
        chroma_path = PROJECT_ROOT / chroma_path

    return Settings(
        project_root=PROJECT_ROOT,
        groq_api_key=os.getenv("GROQ_API_KEY", ""),
        chroma_path=chroma_path,
        embedding_model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"),
        schemes_path=SCHEMES_PATH,
        cors_origins=parse_cors_origins(os.getenv("CORS_ORIGINS")),
    )
