"""FundFacts API (Railway). UI is served on Vercel from src/app/static/."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.common.config import get_settings, load_schemes
from src.guardrails.pipeline import ask
from src.rag.generator import Generator
from src.rag.retriever import Retriever
from src.rag.schemas import AskRequest, AskResponse

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="FundFacts API",
    description="Facts-only mutual fund FAQ API. UI is on Vercel. No investment advice.",
    version="1.0.0",
)

_cors_origins = get_settings().cors_origins
# Always allow Vercel production + preview hosts; CORS_ORIGINS adds exact extras.
_VERCEL_ORIGIN_RE = r"https://[\w.-]+\.vercel\.app"
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(_cors_origins),
    allow_origin_regex=_VERCEL_ORIGIN_RE,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

_retriever: Retriever | None = None
_generator: Generator | None = None


def _get_retriever() -> Retriever:
    global _retriever
    if _retriever is None:
        _retriever = Retriever()
    return _retriever


def _get_generator() -> Generator:
    global _generator
    if _generator is None:
        _generator = Generator()
    return _generator


def _status_payload() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "FundFacts API",
        "disclaimer": "Facts-only. No investment advice.",
        "ui": "Hosted on Vercel (static FundFacts). This host is API-only.",
        "endpoints": {
            "health": "/api/health",
            "meta": "/api/meta",
            "ask": "POST /api/ask",
            "docs": "/docs",
        },
        "chroma_path": str(settings.chroma_path),
        "embedding_model": settings.embedding_model,
        "groq_configured": bool(settings.groq_api_key),
        "cors_origins": list(settings.cors_origins),
        "cors_vercel_regex": True,
    }


@app.get("/")
def root() -> dict:
    """Railway domain root → API status (UI lives on Vercel)."""
    return _status_payload()


@app.get("/api/health")
def health() -> dict:
    return _status_payload()


@app.get("/api/meta")
def meta() -> dict:
    schemes = [
        {
            "scheme_id": s.scheme_id,
            "name": s.name,
            "amc": s.amc,
            "category": s.category,
            "url": s.url,
        }
        for s in load_schemes()
    ]
    return {
        "product": "FundFacts",
        "disclaimer": "Facts-only. No investment advice.",
        "scheme_count": len(schemes),
        "schemes": schemes,
    }


@app.post("/api/ask", response_model=AskResponse)
def ask_endpoint(body: AskRequest) -> AskResponse:
    question = (body.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    try:
        return ask(
            question,
            scheme_id=body.scheme_id,
            retriever=_get_retriever(),
            generator=_get_generator(),
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


# Optional local fallback: open /static/index.html while developing without Vercel.
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
