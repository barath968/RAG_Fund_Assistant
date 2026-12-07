"""
Basic smoke test: show sample embeddings + ask factual questions against Chroma.

Run from repo root:
  .venv\\Scripts\\python.exe scripts\\verify_embeddings.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow `python scripts/verify_embeddings.py` without installing the package.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import chromadb
from chromadb.config import Settings as ChromaSettings

from src.common.config import get_settings
from src.ingest.index import COLLECTION_NAME, _get_embedding_model

# (question, scheme_id, expected_section_substring_or_keywords)
CASES = [
    (
        "What is the expense ratio of HDFC Mid Cap Fund Direct Growth?",
        "hdfc-mid-cap",
        ["expense_ratio", "faq"],
        ["0.73", "expense ratio"],
    ),
    (
        "What is the exit load for ICICI Prudential Large Cap Fund Direct Growth?",
        "icici-large-cap",
        ["exit_load", "exit_load_tax"],
        ["exit load", "1%"],
    ),
    (
        "What is the minimum SIP amount for HDFC Small Cap Fund?",
        "hdfc-small-cap",
        ["min_sip", "minimum_investments", "faq"],
        ["100", "sip"],
    ),
    (
        "What is the riskometer of ICICI Prudential Silver ETF FoF?",
        "icici-silver-etf-fof",
        ["riskometer"],
        ["very high", "risk"],
    ),
    (
        "What is the benchmark of HDFC Large Cap Fund Direct Growth?",
        "hdfc-large-cap",
        ["benchmark", "about_objective"],
        ["benchmark", "nifty"],
    ),
    (
        "What is the fund size / AUM of ICICI Prudential Mid Cap?",
        "icici-mid-cap",
        ["fund_size", "faq"],
        ["cr", "fund size", "aum"],
    ),
]


def _preview_vector(vec: list[float], n: int = 8) -> str:
    head = ", ".join(f"{x:.4f}" for x in vec[:n])
    return f"[{head}, ...]  dim={len(vec)}"


def main() -> int:
    settings = get_settings()
    print("=" * 72)
    print("EMBEDDING SMOKE TEST")
    print("=" * 72)
    print(f"Model      : {settings.embedding_model}")
    print(f"Chroma path: {settings.chroma_path}")
    print(f"Collection : {COLLECTION_NAME}")
    print()

    model = _get_embedding_model(settings.embedding_model)
    client = chromadb.PersistentClient(
        path=str(settings.chroma_path),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    collection = client.get_collection(COLLECTION_NAME)
    count = collection.count()
    print(f"Stored docs : {count}")
    if count <= 0:
        print("FAIL: Chroma collection is empty. Run: python -m src.ingest.index")
        return 1

    # --- Show one stored embedding sample ---
    sample = collection.get(
        limit=1,
        include=["embeddings", "documents", "metadatas"],
    )
    sample_id = sample["ids"][0]
    sample_docs = sample.get("documents") or []
    sample_metas = sample.get("metadatas") or []
    sample_embs = sample.get("embeddings")
    sample_doc = sample_docs[0] if sample_docs else ""
    sample_meta = sample_metas[0] if sample_metas else {}
    if sample_embs is None or len(sample_embs) == 0:
        sample_emb_list: list[float] = []
    else:
        sample_emb_list = [float(x) for x in sample_embs[0]]

    print("-" * 72)
    print("SAMPLE STORED CHUNK")
    print("-" * 72)
    print(f"chunk_id : {sample_id}")
    print(f"scheme   : {sample_meta.get('scheme_id')}")
    print(f"section  : {sample_meta.get('section')}")
    print(f"text     : {sample_doc[:160]}{'...' if len(sample_doc) > 160 else ''}")
    print(f"embedding: {_preview_vector(sample_emb_list)}")
    print()

    # --- Ask questions and check top matches ---
    print("-" * 72)
    print("QUESTION → RETRIEVAL CHECKS")
    print("-" * 72)

    passed = 0
    failed = 0

    for i, (question, scheme_id, ok_sections, keywords) in enumerate(CASES, start=1):
        q_emb = model.encode([question], normalize_embeddings=True).tolist()
        print(f"\n[{i}] Q: {question}")
        print(f"    query embedding: {_preview_vector(q_emb[0])}")

        result = collection.query(
            query_embeddings=q_emb,
            n_results=3,
            where={"scheme_id": scheme_id},
            include=["documents", "metadatas", "distances"],
        )
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        dists = (result.get("distances") or [[]])[0]

        if not docs:
            print("    RESULT: FAIL (no hits)")
            failed += 1
            continue

        for rank, (doc, meta, dist) in enumerate(zip(docs, metas, dists), start=1):
            print(
                f"    #{rank} dist={dist:.4f} section={meta.get('section')} "
                f"| {doc[:110]}{'...' if len(doc) > 110 else ''}"
            )

        top_doc = (docs[0] or "").lower()
        top_section = str((metas[0] or {}).get("section") or "")
        section_ok = top_section in ok_sections
        keyword_ok = any(k.lower() in top_doc for k in keywords)
        ok = section_ok and keyword_ok

        if ok:
            print(
                f"    RESULT: PASS  (section={top_section!r} matches "
                f"{ok_sections}, keyword hit)"
            )
            passed += 1
        else:
            print(
                f"    RESULT: FAIL  (section={top_section!r}, "
                f"expected one of {ok_sections}; keyword_ok={keyword_ok})"
            )
            failed += 1

    print()
    print("=" * 72)
    print(f"SUMMARY: {passed} passed, {failed} failed (of {len(CASES)})")
    print("=" * 72)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
