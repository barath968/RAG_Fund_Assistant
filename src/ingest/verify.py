"""P1 Task 5: Sanity-check raw / processed / chunks / Chroma corpus coverage."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.common.config import PROJECT_ROOT, get_settings, load_schemes
from src.common.logging import get_logger
from src.ingest.index import COLLECTION_NAME
from src.ingest.constants import CORE_FACT_FIELDS

logger = get_logger("faq_rag.verify")

RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
CHUNKS_DIR = PROJECT_ROOT / "data" / "chunks"
MANIFEST_PATH = PROJECT_ROOT / "data" / "manifest" / "index_manifest.json"

GROWW_PREFIX = "https://groww.in/mutual-funds/"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _check_raw(scheme_id: str, errors: list[str]) -> None:
    html = RAW_DIR / f"{scheme_id}.html"
    meta = RAW_DIR / f"{scheme_id}.meta.json"
    if not html.exists():
        errors.append(f"[{scheme_id}] missing raw HTML: {html}")
    elif html.stat().st_size < 1_000:
        errors.append(f"[{scheme_id}] raw HTML too small ({html.stat().st_size} bytes)")
    if not meta.exists():
        errors.append(f"[{scheme_id}] missing raw meta: {meta}")
        return
    try:
        meta_doc = json.loads(meta.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"[{scheme_id}] invalid meta JSON: {exc}")
        return
    if meta_doc.get("status") != "ok":
        errors.append(
            f"[{scheme_id}] fetch status={meta_doc.get('status')!r} "
            f"error={meta_doc.get('error')!r}"
        )


def _check_processed(scheme_id: str, errors: list[str]) -> dict[str, Any] | None:
    facts_path = PROCESSED_DIR / scheme_id / "facts.json"
    page_path = PROCESSED_DIR / scheme_id / "page.txt"
    if not facts_path.exists():
        errors.append(f"[{scheme_id}] missing processed facts.json")
        return None
    if not page_path.exists():
        errors.append(f"[{scheme_id}] missing processed page.txt")

    try:
        facts_doc = json.loads(facts_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"[{scheme_id}] invalid facts.json: {exc}")
        return None

    if facts_doc.get("parse_status") != "ok":
        errors.append(
            f"[{scheme_id}] parse_status={facts_doc.get('parse_status')!r} "
            f"error={facts_doc.get('error')!r}"
        )

    facts = facts_doc.get("facts") or {}
    missing_listed = set(facts_doc.get("missing_fields") or [])
    for field in CORE_FACT_FIELDS:
        value = facts.get(field)
        present = value is not None and str(value).strip() != ""
        if not present and field not in missing_listed:
            errors.append(
                f"[{scheme_id}] core field {field!r} empty but not listed in missing_fields"
            )
        if present and field in missing_listed:
            errors.append(
                f"[{scheme_id}] core field {field!r} present but still in missing_fields"
            )

    # Required FAQ fields must exist unless explicitly marked missing.
    required_for_answers = (
        "expense_ratio",
        "exit_load",
        "min_sip",
        "lock_in",
        "riskometer",
        "benchmark",
        "fund_size",
    )
    for field in required_for_answers:
        value = facts.get(field)
        present = value is not None and str(value).strip() != ""
        if not present and field not in missing_listed:
            errors.append(f"[{scheme_id}] required fact {field!r} missing")

    source_url = str(facts_doc.get("source_url") or "")
    if not source_url.startswith(GROWW_PREFIX):
        errors.append(f"[{scheme_id}] invalid Groww source_url in facts: {source_url!r}")

    return facts_doc


def _check_chunks(scheme_id: str, errors: list[str]) -> list[dict[str, Any]]:
    path = CHUNKS_DIR / f"{scheme_id}.jsonl"
    if not path.exists():
        errors.append(f"[{scheme_id}] missing chunks JSONL: {path}")
        return []
    try:
        rows = _load_jsonl(path)
    except json.JSONDecodeError as exc:
        errors.append(f"[{scheme_id}] invalid chunks JSONL: {exc}")
        return []
    if not rows:
        errors.append(f"[{scheme_id}] empty chunks JSONL")
        return []

    sections = {str(r.get("section")) for r in rows}
    for required_section in ("expense_ratio", "exit_load", "min_sip"):
        if required_section not in sections:
            errors.append(
                f"[{scheme_id}] chunks missing required section {required_section!r}"
            )

    for i, row in enumerate(rows):
        source_url = str(row.get("source_url") or "")
        if not source_url.startswith(GROWW_PREFIX):
            errors.append(
                f"[{scheme_id}] chunk[{i}] invalid Groww source_url: {source_url!r}"
            )
        if not str(row.get("text") or "").strip():
            errors.append(f"[{scheme_id}] chunk[{i}] empty text")
        if not str(row.get("chunk_id") or "").strip():
            errors.append(f"[{scheme_id}] chunk[{i}] missing chunk_id")
        if row.get("scheme_id") != scheme_id:
            errors.append(
                f"[{scheme_id}] chunk[{i}] scheme_id mismatch: {row.get('scheme_id')!r}"
            )
    return rows


def _check_chroma(
    scheme_ids: list[str],
    *,
    errors: list[str],
    collection_name: str = COLLECTION_NAME,
) -> None:
    settings = get_settings()
    chroma_path = settings.chroma_path
    if not chroma_path.exists():
        errors.append(f"Chroma path missing: {chroma_path}")
        return

    try:
        import chromadb
        from chromadb.config import Settings as ChromaSettings
    except ImportError as exc:
        errors.append(f"chromadb not installed: {exc}")
        return

    client = chromadb.PersistentClient(
        path=str(chroma_path),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    try:
        collection = client.get_collection(collection_name)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Chroma collection {collection_name!r} missing: {exc}")
        return

    total = collection.count()
    if total <= 0:
        errors.append("Chroma collection is empty")

    for scheme_id in scheme_ids:
        result = collection.get(where={"scheme_id": scheme_id}, include=["metadatas"])
        ids = result.get("ids") or []
        if not ids:
            errors.append(f"[{scheme_id}] no Chroma documents for scheme_id filter")
            continue
        for meta in result.get("metadatas") or []:
            if not meta:
                continue
            url = str(meta.get("source_url") or "")
            if not url.startswith(GROWW_PREFIX):
                errors.append(
                    f"[{scheme_id}] Chroma metadata has invalid source_url: {url!r}"
                )


def _check_manifest(scheme_ids: list[str], errors: list[str]) -> None:
    if not MANIFEST_PATH.exists():
        errors.append(f"Missing index manifest: {MANIFEST_PATH}")
        return
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"Invalid index_manifest.json: {exc}")
        return

    listed = set(manifest.get("scheme_ids") or [])
    expected = set(scheme_ids)
    if listed != expected:
        errors.append(
            "Manifest scheme_ids mismatch: "
            f"missing={sorted(expected - listed)} extra={sorted(listed - expected)}"
        )
    if int(manifest.get("scheme_count") or 0) != len(expected):
        errors.append(
            f"Manifest scheme_count={manifest.get('scheme_count')} "
            f"expected={len(expected)}"
        )
    if not manifest.get("embedding_model"):
        errors.append("Manifest missing embedding_model")
    if not manifest.get("last_refresh_date"):
        errors.append("Manifest missing last_refresh_date")


def verify_corpus(
    *,
    scheme_ids: list[str] | None = None,
    skip_chroma: bool = False,
) -> list[str]:
    """Run all corpus checks; return list of error strings (empty = pass)."""
    schemes = load_schemes()
    if scheme_ids:
        wanted = set(scheme_ids)
        schemes = [s for s in schemes if s.scheme_id in wanted]
        missing = wanted - {s.scheme_id for s in schemes}
        if missing:
            return [f"Unknown scheme_id(s): {sorted(missing)}"]

    ids = [s.scheme_id for s in schemes]
    if len(ids) != 10 and scheme_ids is None:
        # Full-corpus runs must cover the configured 10 schemes.
        errors = [f"Expected 10 schemes in schemes.yaml, found {len(ids)}"]
    else:
        errors = []

    for scheme_id in ids:
        _check_raw(scheme_id, errors)
        _check_processed(scheme_id, errors)
        _check_chunks(scheme_id, errors)

    _check_manifest(ids, errors)
    if not skip_chroma:
        _check_chroma(ids, errors=errors)

    return errors


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify offline corpus: raw / processed / chunks / Chroma"
    )
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        help="Verify only this scheme_id (repeatable). Default: all schemes.",
    )
    parser.add_argument(
        "--skip-chroma",
        action="store_true",
        help="Skip Chroma collection checks (useful before index).",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    errors = verify_corpus(scheme_ids=args.scheme_ids, skip_chroma=args.skip_chroma)
    if errors:
        logger.error("Verify FAILED (%s issue(s)):", len(errors))
        for err in errors:
            logger.error("  - %s", err)
        return 1
    logger.info("Verify OK: raw/processed/chunks/Chroma checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
