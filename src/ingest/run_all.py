"""P1 Task 6: Run offline pipeline fetch → parse → chunk → index → verify.

Stage modules are imported lazily so production (no Playwright) can run
`--from-stage index` without installing fetch deps.
"""

from __future__ import annotations

import argparse
import sys

from src.common.logging import get_logger

logger = get_logger("faq_rag.run_all")

STAGES = ("fetch", "parse", "chunk", "index", "verify")

# Mirrors src.ingest.fetch defaults (avoid importing playwright at module load).
_DEFAULT_SLEEP_SECONDS = 2.0
_DEFAULT_TIMEOUT_MS = 60_000


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run the offline Groww corpus pipeline: "
            "fetch → parse → chunk → index → verify"
        )
    )
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        help="Limit pipeline to this scheme_id (repeatable). Default: all schemes.",
    )
    parser.add_argument(
        "--from-stage",
        choices=STAGES,
        default="fetch",
        help="Start from this stage (default: fetch).",
    )
    parser.add_argument(
        "--to-stage",
        choices=STAGES,
        default="verify",
        help="Stop after this stage (default: verify). Use with --from-stage index --to-stage index on prod boot.",
    )
    parser.add_argument(
        "--skip-fetch",
        action="store_true",
        help="Alias for --from-stage parse (use existing data/raw).",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=_DEFAULT_SLEEP_SECONDS,
        help=f"Fetch sleep between pages (default: {_DEFAULT_SLEEP_SECONDS})",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=_DEFAULT_TIMEOUT_MS,
        help=f"Fetch timeout ms (default: {_DEFAULT_TIMEOUT_MS})",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run Playwright headed during fetch.",
    )
    return parser.parse_args(argv)


def _stage_index(stage: str) -> int:
    return STAGES.index(stage)


def run_pipeline(
    *,
    scheme_ids: list[str] | None = None,
    from_stage: str = "fetch",
    to_stage: str = "verify",
    sleep_seconds: float = _DEFAULT_SLEEP_SECONDS,
    timeout_ms: int = _DEFAULT_TIMEOUT_MS,
    headless: bool = True,
) -> int:
    """Execute pipeline stages in order. Returns process exit code."""
    start = _stage_index(from_stage)
    end = _stage_index(to_stage)
    if end < start:
        logger.error("--to-stage (%s) is before --from-stage (%s)", to_stage, from_stage)
        return 1

    def _run(stage: str) -> bool:
        return start <= _stage_index(stage) <= end

    if _run("fetch"):
        from src.ingest import fetch as fetch_mod

        logger.info("=== Stage: fetch ===")
        results = fetch_mod.fetch_all(
            scheme_ids=scheme_ids,
            sleep_seconds=sleep_seconds,
            timeout_ms=timeout_ms,
            headless=headless,
        )
        failed = [r for r in results if r.status != "ok"]
        if failed:
            for item in failed:
                logger.error("%s -> %s (%s)", item.scheme_id, item.status, item.error)
            return 1

    if _run("parse"):
        from src.ingest import parse as parse_mod

        logger.info("=== Stage: parse ===")
        results = parse_mod.parse_all(scheme_ids=scheme_ids)
        failed = [r for r in results if r.parse_status != "ok"]
        if failed:
            for item in failed:
                logger.error("%s -> %s", item.scheme_id, item.error)
            return 1

    if _run("chunk"):
        from src.ingest import chunk as chunk_mod

        logger.info("=== Stage: chunk ===")
        try:
            chunk_mod.chunk_all(scheme_ids=scheme_ids)
        except FileNotFoundError as exc:
            logger.error("%s", exc)
            return 1

    if _run("index"):
        from src.ingest import index as index_mod

        logger.info("=== Stage: index ===")
        try:
            index_mod.index_chunks(scheme_ids=scheme_ids, reset_collection=True)
        except (FileNotFoundError, ValueError) as exc:
            logger.error("%s", exc)
            return 1

    if _run("verify"):
        from src.ingest import verify as verify_mod

        logger.info("=== Stage: verify ===")
        errors = verify_mod.verify_corpus(scheme_ids=scheme_ids)
        if errors:
            logger.error("Verify FAILED (%s issue(s)):", len(errors))
            for err in errors:
                logger.error("  - %s", err)
            return 1
        logger.info("Verify OK")

    logger.info("Pipeline complete")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    from_stage = "parse" if args.skip_fetch else args.from_stage
    return run_pipeline(
        scheme_ids=args.scheme_ids,
        from_stage=from_stage,
        to_stage=args.to_stage,
        sleep_seconds=args.sleep,
        timeout_ms=args.timeout_ms,
        headless=not args.headed,
    )


if __name__ == "__main__":
    raise SystemExit(main())
