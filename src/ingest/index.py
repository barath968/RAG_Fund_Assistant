"""P1 Task 4: Embed chunks with BGE-small and upsert into Chroma."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.common.config import PROJECT_ROOT, get_settings, load_schemes
from src.common.logging import get_logger

logger = get_logger("faq_rag.index")

CHUNKS_DIR = PROJECT_ROOT / "data" / "chunks"
MANIFEST_DIR = PROJECT_ROOT / "data" / "manifest"
COLLECTION_NAME = "mf_faq_chunks"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{line_no}: {exc}") from exc
    return rows


def load_all_chunks(
    chunks_dir: Path | None = None,
    *,
    scheme_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load chunk JSONL files for configured (or selected) schemes."""
    chunks_dir = chunks_dir or CHUNKS_DIR
    schemes = load_schemes()
    if scheme_ids:
        wanted = set(scheme_ids)
        schemes = [s for s in schemes if s.scheme_id in wanted]
        missing = wanted - {s.scheme_id for s in schemes}
        if missing:
            raise ValueError(f"Unknown scheme_id(s): {sorted(missing)}")

    all_chunks: list[dict[str, Any]] = []
    for scheme in schemes:
        path = chunks_dir / f"{scheme.scheme_id}.jsonl"
        if not path.exists():
            raise FileNotFoundError(f"Missing chunks for {scheme.scheme_id}: {path}")
        rows = _load_jsonl(path)
        if not rows:
            raise ValueError(f"Empty chunks file: {path}")
        all_chunks.extend(rows)
    return all_chunks


def _get_embedding_model(model_name: str):
    from sentence_transformers import SentenceTransformer

    logger.info("Loading embedding model: %s", model_name)
    return SentenceTransformer(model_name)


def _get_collection(chroma_path: Path, collection_name: str = COLLECTION_NAME):
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    chroma_path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(
        path=str(chroma_path),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    return client, client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def _embed_texts(model, texts: list[str], *, batch_size: int = 64) -> list[list[float]]:
    vectors = model.encode(
        texts,
        batch_size=batch_size,
        show_progress_bar=len(texts) > 32,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    return [vec.tolist() for vec in vectors]


def index_chunks(
    chunks: list[dict[str, Any]] | None = None,
    *,
    chunks_dir: Path | None = None,
    chroma_path: Path | None = None,
    embedding_model: str | None = None,
    scheme_ids: list[str] | None = None,
    collection_name: str = COLLECTION_NAME,
    reset_collection: bool = True,
) -> dict[str, Any]:
    """Embed chunks and upsert into Chroma; write index_manifest.json."""
    settings = get_settings()
    chroma_path = chroma_path or settings.chroma_path
    embedding_model = embedding_model or settings.embedding_model
    chunks = chunks if chunks is not None else load_all_chunks(
        chunks_dir, scheme_ids=scheme_ids
    )

    if not chunks:
        raise ValueError("No chunks to index")

    # Validate required metadata before touching Chroma.
    required = ("chunk_id", "scheme_id", "amc", "section", "text", "source_url")
    for i, chunk in enumerate(chunks):
        missing = [k for k in required if not chunk.get(k)]
        if missing:
            raise ValueError(f"Chunk[{i}] missing fields: {missing}")

    model = _get_embedding_model(embedding_model)
    texts = [str(c["text"]) for c in chunks]
    embeddings = _embed_texts(model, texts)

    client, collection = _get_collection(chroma_path, collection_name=collection_name)
    if reset_collection:
        # Full rebuild keeps offline corpus deterministic.
        try:
            client.delete_collection(collection_name)
        except Exception:  # noqa: BLE001 - collection may not exist yet
            pass
        _, collection = _get_collection(chroma_path, collection_name=collection_name)

    ids = [str(c["chunk_id"]) for c in chunks]
    documents = texts
    metadatas = [
        {
            "scheme_id": str(c["scheme_id"]),
            "amc": str(c["amc"]),
            "scheme_name": str(c.get("scheme_name") or ""),
            "section": str(c["section"]),
            "source_url": str(c["source_url"]),
            "fetched_at": str(c.get("fetched_at") or ""),
        }
        for c in chunks
    ]

    # Chroma upsert in batches to avoid large payloads.
    batch_size = 100
    for start in range(0, len(ids), batch_size):
        end = start + batch_size
        collection.upsert(
            ids=ids[start:end],
            embeddings=embeddings[start:end],
            documents=documents[start:end],
            metadatas=metadatas[start:end],
        )

    scheme_ids_present = sorted({str(c["scheme_id"]) for c in chunks})
    fetched_dates = [str(c.get("fetched_at") or "") for c in chunks if c.get("fetched_at")]
    last_refresh = max(fetched_dates) if fetched_dates else _utc_now_iso()

    manifest = {
        "collection_name": collection_name,
        "scheme_count": len(scheme_ids_present),
        "scheme_ids": scheme_ids_present,
        "chunk_count": len(chunks),
        "embedding_model": embedding_model,
        "chroma_path": str(chroma_path.relative_to(PROJECT_ROOT)).replace("\\", "/")
        if chroma_path.is_relative_to(PROJECT_ROOT)
        else str(chroma_path),
        "last_refresh_date": last_refresh[:10] if last_refresh else None,
        "indexed_at": _utc_now_iso(),
    }

    MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = MANIFEST_DIR / "index_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    logger.info(
        "Indexed %s chunks / %s schemes into %s (manifest=%s)",
        manifest["chunk_count"],
        manifest["scheme_count"],
        collection_name,
        manifest_path.relative_to(PROJECT_ROOT),
    )
    return manifest


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Embed data/chunks/*.jsonl into Chroma with BGE-small"
    )
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        help="Index only this scheme_id (repeatable). Default: all schemes.",
    )
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Upsert without deleting the existing collection first.",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    try:
        index_chunks(scheme_ids=args.scheme_ids, reset_collection=not args.no_reset)
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
