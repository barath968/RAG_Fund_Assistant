"""FundFacts web app: FastAPI + Stitch-designed static UI."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from src.common.config import get_settings, load_schemes
from src.guardrails.pipeline import ask
from src.rag.generator import Generator
from src.rag.retriever import Retriever
from src.rag.schemas import AskRequest, AskResponse

STATIC_DIR = Path(__file__).resolve().parent / "static"
_NO_CACHE = {
    "Cache-Control": "no-store, max-age=0",
    "Pragma": "no-cache",
}
_EMPTY_CONFIG_JS = 'window.FUNDFACHS_API_BASE = "";\n'

app = FastAPI(
    title="FundFacts",
    description="Facts-only mutual fund FAQ assistant. No investment advice.",
    version="1.0.0",
)


class NoCacheStaticMiddleware(BaseHTTPMiddleware):
    """Avoid stale UI after HTML/JS edits (browser was keeping the old FundFacts shell)."""

    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        path = request.url.path
        if path == "/" or path.startswith("/static/") or path in {
            "/app.js",
            "/config.js",
        }:
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response


app.add_middleware(NoCacheStaticMiddleware)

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


def _static_file(name: str, media_type: str | None = None) -> FileResponse:
    return FileResponse(
        STATIC_DIR / name,
        media_type=media_type,
        headers=dict(_NO_CACHE),
    )


@app.get("/api/health")
def health() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "disclaimer": "Facts-only. No investment advice.",
        "chroma_path": str(settings.chroma_path),
        "embedding_model": settings.embedding_model,
        "groq_configured": bool(settings.groq_api_key),
        "cors_origins": list(settings.cors_origins),
        "cors_vercel_regex": True,
    }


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


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html", headers=dict(_NO_CACHE))


@app.get("/app.js")
def app_js() -> FileResponse:
    """Root path for relative script tags (Vercel + monolith dual-compat)."""
    return _static_file("app.js", media_type="application/javascript")


@app.get("/config.js")
def config_js() -> Response:
    """API base for split deploys; empty string keeps same-origin local/monolith."""
    path = STATIC_DIR / "config.js"
    if path.is_file():
        return _static_file("config.js", media_type="application/javascript")
    return Response(
        content=_EMPTY_CONFIG_JS,
        media_type="application/javascript",
        headers=dict(_NO_CACHE),
    )


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
