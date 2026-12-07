"""P2 Task 1: Metadata-filtered cosine retrieval over Chroma FAQ chunks."""

from __future__ import annotations

import argparse
import re
from dataclasses import asdict, dataclass
from functools import lru_cache
from typing import Any, Sequence

import chromadb
from chromadb.config import Settings as ChromaSettings

from src.common.config import get_settings, load_schemes
from src.common.logging import get_logger
from src.ingest.index import COLLECTION_NAME, _get_embedding_model

logger = get_logger("faq_rag.retriever")

# Plan defaults grounded in live index measurements.
DEFAULT_N_RESULTS = 5
DEFAULT_KEEP_TOP_K = 3
DEFAULT_MAX_DISTANCE = 0.30

# Structured fact sections preferred over faq when distances are close.
STRUCTURED_FACT_SECTIONS = frozenset(
    {
        "expense_ratio",
        "exit_load",
        "min_sip",
        "lock_in",
        "riskometer",
        "benchmark",
        "fund_size",
        "nav",
        "min_lumpsum",
        "tax_implication",
        "stamp_duty",
        "fund_manager",
        "isin",
        "minimum_investments",
        "exit_load_tax",
        "about_objective",
    }
)

# Soft section routing: (compiled patterns, preferred sections). First match wins.
_SECTION_ROUTES: list[tuple[re.Pattern[str], tuple[str, ...]]] = [
    (
        re.compile(r"\bexpense\s*ratio\b|\bter\b", re.I),
        ("expense_ratio", "faq"),
    ),
    (
        re.compile(r"\bexit\s*load\b", re.I),
        ("exit_load", "exit_load_tax"),
    ),
    (
        re.compile(
            r"\b(?:min(?:imum)?\s+sip|sip\s+amount|minimum\s+sip)\b",
            re.I,
        ),
        ("min_sip", "minimum_investments", "faq"),
    ),
    (
        re.compile(r"\block[\s-]?in\b", re.I),
        ("lock_in",),
    ),
    (
        re.compile(r"\briskometer\b|\brisk\s*level\b|\brisk\s*rating\b|\brisk\b", re.I),
        ("riskometer",),
    ),
    (
        re.compile(r"\bbenchmark\b", re.I),
        ("benchmark", "about_objective"),
    ),
    (
        re.compile(r"\b(?:aum|fund\s*size|assets?\s+under\s+management)\b", re.I),
        ("fund_size", "faq"),
    ),
    (
        re.compile(r"\bstamp\s*duty\b", re.I),
        ("stamp_duty", "exit_load_tax"),
    ),
    (
        re.compile(r"\btax(?:ation|es)?\b|\bltcg\b|\bstcg\b", re.I),
        ("tax_implication", "exit_load_tax"),
    ),
    (
        re.compile(r"\bnav\b|net\s+asset\s+value", re.I),
        ("nav", "faq"),
    ),
    (
        re.compile(r"\bisin\b", re.I),
        ("isin",),
    ),
    (
        re.compile(r"\bfund\s*managers?\b|\bwho\s+manages\b", re.I),
        ("fund_manager",),
    ),
]


@dataclass(frozen=True)
class RetrievalHit:
    chunk_id: str
    text: str
    section: str
    scheme_id: str
    source_url: str
    fetched_at: str
    distance: float
    score: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_preferred_sections(question: str) -> tuple[str, ...]:
    """Map question keywords → preferred Chroma `section` values (soft routing)."""
    text = (question or "").strip()
    if not text:
        return ()
    for pattern, sections in _SECTION_ROUTES:
        if pattern.search(text):
            return sections
    return ()


def _adjusted_rank_key(
    *,
    distance: float,
    section: str,
    preferred: Sequence[str],
) -> tuple[int, int, int, float]:
    """
    Sort key (lower is better):
    1) preferred-section miss
    2) faq vs structured when both preferred / unpreferred
    3) raw cosine distance
    """
    preferred_set = set(preferred)
    in_preferred = 0 if (not preferred_set or section in preferred_set) else 1
    # Among equals, prefer structured fact over faq.
    faq_penalty = 1 if section == "faq" else 0
    structured_bonus = 0 if section in STRUCTURED_FACT_SECTIONS else 1
    return (in_preferred, faq_penalty, structured_bonus, distance)


@lru_cache(maxsize=1)
def _load_model(model_name: str):
    return _get_embedding_model(model_name)


@lru_cache(maxsize=1)
def _load_collection(chroma_path: str, collection_name: str):
    client = chromadb.PersistentClient(
        path=chroma_path,
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    return client.get_collection(collection_name)


class Retriever:
    """Scheme-filtered dense retriever over the offline Groww FAQ index."""

    def __init__(
        self,
        *,
        chroma_path: str | None = None,
        embedding_model: str | None = None,
        collection_name: str = COLLECTION_NAME,
        n_results: int = DEFAULT_N_RESULTS,
        keep_top_k: int = DEFAULT_KEEP_TOP_K,
        max_distance: float = DEFAULT_MAX_DISTANCE,
    ) -> None:
        settings = get_settings()
        self.chroma_path = str(chroma_path or settings.chroma_path)
        self.embedding_model = embedding_model or settings.embedding_model
        self.collection_name = collection_name
        self.n_results = n_results
        self.keep_top_k = keep_top_k
        self.max_distance = max_distance
        self._model = None
        self._collection = None

    def _ensure_ready(self) -> None:
        if self._model is None:
            self._model = _load_model(self.embedding_model)
        if self._collection is None:
            self._collection = _load_collection(self.chroma_path, self.collection_name)

    def embed_query(self, question: str) -> list[float]:
        """Encode question with the same BGE-small settings used at index time."""
        self._ensure_ready()
        assert self._model is not None
        vector = self._model.encode(
            [question],
            normalize_embeddings=True,
            convert_to_numpy=True,
        )[0]
        return vector.tolist()

    def retrieve(
        self,
        question: str,
        scheme_id: str,
        *,
        section: str | None = None,
        n_results: int | None = None,
        keep_top_k: int | None = None,
        max_distance: float | None = None,
    ) -> list[RetrievalHit]:
        """
        Retrieve evidence chunks for a factual question.

        Always hard-filters by scheme_id. Soft-reranks by section intent.
        Returns [] when nothing passes the distance threshold.
        """
        question = (question or "").strip()
        scheme_id = (scheme_id or "").strip()
        if not question:
            raise ValueError("question must be non-empty")
        if not scheme_id:
            raise ValueError("scheme_id must be non-empty")

        self._ensure_ready()
        assert self._collection is not None

        n_results = n_results if n_results is not None else self.n_results
        keep_top_k = keep_top_k if keep_top_k is not None else self.keep_top_k
        max_distance = max_distance if max_distance is not None else self.max_distance

        preferred = resolve_preferred_sections(question)
        if section:
            # Explicit override from caller (e.g. future resolver hint).
            preferred = (section,) + tuple(s for s in preferred if s != section)

        query_embedding = self.embed_query(question)
        raw = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where={"scheme_id": scheme_id},
            include=["documents", "metadatas", "distances"],
        )

        ids = (raw.get("ids") or [[]])[0]
        docs = (raw.get("documents") or [[]])[0]
        metas = (raw.get("metadatas") or [[]])[0]
        dists = (raw.get("distances") or [[]])[0]

        asking_isin = "isin" in preferred
        candidates: list[RetrievalHit] = []
        for chunk_id, text, meta, distance in zip(ids, docs, metas, dists):
            meta = meta or {}
            dist = float(distance)
            if dist > max_distance:
                continue
            sec = str(meta.get("section") or "")
            # Known false-positive: skip isin unless the question asks for it.
            if sec == "isin" and not asking_isin:
                continue
            hit = RetrievalHit(
                chunk_id=str(chunk_id),
                text=str(text or ""),
                section=sec,
                scheme_id=str(meta.get("scheme_id") or scheme_id),
                source_url=str(meta.get("source_url") or ""),
                fetched_at=str(meta.get("fetched_at") or ""),
                distance=dist,
                score=1.0 - dist,
            )
            if not hit.text.strip():
                continue
            candidates.append(hit)

        candidates.sort(
            key=lambda h: _adjusted_rank_key(
                distance=h.distance,
                section=h.section,
                preferred=preferred,
            )
        )
        kept = candidates[:keep_top_k]
        logger.info(
            "retrieve scheme=%s preferred=%s raw=%s kept=%s",
            scheme_id,
            ",".join(preferred) or "-",
            len(ids),
            len(kept),
        )
        return kept


def retrieve(
    question: str,
    scheme_id: str,
    **kwargs: Any,
) -> list[RetrievalHit]:
    """Module-level helper using a process-cached Retriever."""
    return get_retriever().retrieve(question, scheme_id, **kwargs)


@lru_cache(maxsize=1)
def get_retriever() -> Retriever:
    return Retriever()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Retrieve Groww FAQ chunks from Chroma for a factual question"
    )
    parser.add_argument("question", help="Factual question to retrieve for")
    parser.add_argument(
        "--scheme-id",
        required=True,
        help="Hard filter scheme_id (one of schemes.yaml)",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=DEFAULT_KEEP_TOP_K,
        help=f"Hits to keep after rerank (default: {DEFAULT_KEEP_TOP_K})",
    )
    parser.add_argument(
        "--n-results",
        type=int,
        default=DEFAULT_N_RESULTS,
        help=f"Chroma n_results before filters (default: {DEFAULT_N_RESULTS})",
    )
    parser.add_argument(
        "--max-distance",
        type=float,
        default=DEFAULT_MAX_DISTANCE,
        help=f"Drop cosine distance above this (default: {DEFAULT_MAX_DISTANCE})",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    known = {s.scheme_id for s in load_schemes()}
    if args.scheme_id not in known:
        logger.error("Unknown scheme_id %r. Known: %s", args.scheme_id, sorted(known))
        return 1

    preferred = resolve_preferred_sections(args.question)
    print(f"scheme_id : {args.scheme_id}")
    print(f"preferred : {preferred or '(none)'}")
    print(f"question  : {args.question}")
    print("-" * 72)

    hits = Retriever().retrieve(
        args.question,
        args.scheme_id,
        n_results=args.n_results,
        keep_top_k=args.top_k,
        max_distance=args.max_distance,
    )
    if not hits:
        print("No hits above threshold.")
        return 2

    for i, hit in enumerate(hits, start=1):
        print(
            f"#{i} dist={hit.distance:.4f} score={hit.score:.4f} "
            f"section={hit.section} id={hit.chunk_id}"
        )
        print(f"    {hit.text[:160]}{'...' if len(hit.text) > 160 else ''}")
        print(f"    source={hit.source_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
