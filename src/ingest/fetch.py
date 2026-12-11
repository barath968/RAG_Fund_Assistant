"""P1 Task 1: Fetch Groww scheme pages with Playwright and store raw HTML + metadata."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

from src.common.config import PROJECT_ROOT, Scheme, load_schemes
from src.common.logging import get_logger

logger = get_logger("faq_rag.fetch")

RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_TIMEOUT_MS = 60_000
DEFAULT_SLEEP_SECONDS = 2.0
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)


@dataclass
class FetchResult:
    scheme_id: str
    source_url: str
    status: str
    fetched_at: str
    html_path: str | None = None
    meta_path: str | None = None
    http_status: int | None = None
    error: str | None = None
    html_bytes: int | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _paths_for(scheme_id: str, raw_dir: Path) -> tuple[Path, Path]:
    html_path = raw_dir / f"{scheme_id}.html"
    meta_path = raw_dir / f"{scheme_id}.meta.json"
    return html_path, meta_path


def _write_meta(meta_path: Path, result: FetchResult) -> None:
    meta_path.write_text(
        json.dumps(asdict(result), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def fetch_scheme(
    scheme: Scheme,
    *,
    page,
    raw_dir: Path,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> FetchResult:
    """Render one Groww scheme page and persist HTML + side-car metadata."""
    fetched_at = _utc_now_iso()
    html_path, meta_path = _paths_for(scheme.scheme_id, raw_dir)

    result = FetchResult(
        scheme_id=scheme.scheme_id,
        source_url=scheme.url,
        status="error",
        fetched_at=fetched_at,
        html_path=str(html_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        meta_path=str(meta_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
    )

    try:
        response = page.goto(scheme.url, wait_until="domcontentloaded", timeout=timeout_ms)
        # Groww keeps long-lived analytics sockets; networkidle often never settles.
        try:
            page.wait_for_load_state(
                "networkidle", timeout=min(timeout_ms, 30_000)
            )
        except PlaywrightTimeoutError:
            logger.warning(
                "networkidle not reached for %s; continuing with current DOM",
                scheme.scheme_id,
            )
        page.wait_for_selector("body", timeout=timeout_ms)
        # Extra beat for client-side hydration of fund facts.
        page.wait_for_timeout(1500)

        html = page.content()
        html_path.write_text(html, encoding="utf-8")

        result.status = "ok"
        result.http_status = response.status if response is not None else None
        result.html_bytes = len(html.encode("utf-8"))
        result.error = None
        logger.info(
            "Fetched %s (%s bytes, http=%s)",
            scheme.scheme_id,
            result.html_bytes,
            result.http_status,
        )
    except PlaywrightTimeoutError as exc:
        result.status = "timeout"
        result.error = str(exc)
        logger.error("Timeout fetching %s: %s", scheme.scheme_id, exc)
    except Exception as exc:  # noqa: BLE001 - persist failure in meta for offline review
        result.status = "error"
        result.error = str(exc)
        logger.error("Error fetching %s: %s", scheme.scheme_id, exc)

    _write_meta(meta_path, result)
    return result


def fetch_all(
    schemes: Iterable[Scheme] | None = None,
    *,
    raw_dir: Path | None = None,
    sleep_seconds: float = DEFAULT_SLEEP_SECONDS,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    scheme_ids: list[str] | None = None,
    headless: bool = True,
) -> list[FetchResult]:
    """Fetch all (or selected) schemes from Groww into data/raw."""
    raw_dir = raw_dir or RAW_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)

    all_schemes = list(schemes) if schemes is not None else load_schemes()
    if scheme_ids:
        wanted = set(scheme_ids)
        all_schemes = [s for s in all_schemes if s.scheme_id in wanted]
        missing = wanted - {s.scheme_id for s in all_schemes}
        if missing:
            raise ValueError(f"Unknown scheme_id(s): {sorted(missing)}")

    if not all_schemes:
        raise ValueError("No schemes to fetch")

    results: list[FetchResult] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        context = browser.new_context(user_agent=USER_AGENT, locale="en-IN")
        page = context.new_page()
        page.set_default_timeout(timeout_ms)

        for index, scheme in enumerate(all_schemes):
            logger.info(
                "Fetching [%s/%s] %s -> %s",
                index + 1,
                len(all_schemes),
                scheme.scheme_id,
                scheme.url,
            )
            outcome = fetch_scheme(
                scheme, page=page, raw_dir=raw_dir, timeout_ms=timeout_ms
            )
            if outcome.status == "timeout":
                logger.warning("Retrying once after timeout: %s", scheme.scheme_id)
                time.sleep(max(sleep_seconds, 2.0))
                outcome = fetch_scheme(
                    scheme, page=page, raw_dir=raw_dir, timeout_ms=timeout_ms
                )
            results.append(outcome)
            if index < len(all_schemes) - 1 and sleep_seconds > 0:
                time.sleep(sleep_seconds)

        context.close()
        browser.close()

    ok_count = sum(1 for r in results if r.status == "ok")
    logger.info("Fetch complete: %s/%s ok", ok_count, len(results))
    return results


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch Groww mutual-fund scheme pages into data/raw/"
    )
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        help="Fetch only this scheme_id (repeatable). Default: all schemes.",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=DEFAULT_SLEEP_SECONDS,
        help=f"Seconds to sleep between pages (default: {DEFAULT_SLEEP_SECONDS})",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=DEFAULT_TIMEOUT_MS,
        help=f"Navigation timeout in ms (default: {DEFAULT_TIMEOUT_MS})",
    )
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Run browser headed (default: headless)",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    results = fetch_all(
        scheme_ids=args.scheme_ids,
        sleep_seconds=args.sleep,
        timeout_ms=args.timeout_ms,
        headless=not args.headed,
    )
    failed = [r for r in results if r.status != "ok"]
    if failed:
        for item in failed:
            logger.error("%s -> %s (%s)", item.scheme_id, item.status, item.error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
