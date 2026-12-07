"""P1 Task 2: Parse Groww raw HTML into clean text + structured facts JSON."""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from src.common.config import PROJECT_ROOT, Scheme, load_schemes
from src.common.logging import get_logger

logger = get_logger("faq_rag.parse")

RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

# Core fields from problem statement / architecture (used for missing_fields).
CORE_FACT_FIELDS = (
    "expense_ratio",
    "exit_load",
    "min_sip",
    "lock_in",
    "riskometer",
    "benchmark",
    "fund_size",
    "statement_process",
)

# Additional factual fields requested beyond the core list.
EXTRA_FACT_FIELDS = (
    "nav",
    "nav_date",
    "isin",
    "fund_manager",
    "tax_implication",
    "stamp_duty",
    "min_lumpsum",
)

FACT_FIELDS = CORE_FACT_FIELDS + EXTRA_FACT_FIELDS


@dataclass
class ParsedScheme:
    scheme_id: str
    scheme_name: str
    amc: str
    category: str
    source_url: str
    fetched_at: str | None
    parsed_at: str
    facts: dict[str, Any] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    page_txt: str | None = None  # relative path to separate page.txt
    clean_text: str = field(default="", repr=False)  # in-memory only; written to page.txt
    parse_status: str = "ok"
    error: str | None = None

    def to_json_dict(self) -> dict[str, Any]:
        """JSON payload without embedding full page text."""
        payload = asdict(self)
        payload.pop("clean_text", None)
        return payload


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _load_meta(scheme_id: str, raw_dir: Path) -> dict[str, Any]:
    meta_path = raw_dir / f"{scheme_id}.meta.json"
    if not meta_path.exists():
        return {}
    return json.loads(meta_path.read_text(encoding="utf-8"))


def _extract_next_data(html: str) -> dict[str, Any] | None:
    match = re.search(
        r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _mf_payload(next_data: dict[str, Any] | None) -> dict[str, Any]:
    if not next_data:
        return {}
    page_props = next_data.get("props", {}).get("pageProps", {})
    mf = page_props.get("mfServerSideData")
    return mf if isinstance(mf, dict) else {}


def _format_expense_ratio(value: Any) -> str | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
        text = f"{number:.2f}".rstrip("0").rstrip(".")
        return f"{text}%"
    except (TypeError, ValueError):
        text = str(value).strip()
        return text if text.endswith("%") else f"{text}%"


def _expense_ratio_from_mf(mf: dict[str, Any]) -> str | None:
    """
    Prefer Groww's on-page expense ratio (base_expense_ratio).

    Groww's fund card shows base_expense_ratio with the note
    "Exclusive of GST & statutory charges". The total TER field
    expense_ratio includes GST and is used only as a fallback.
    """
    base = mf.get("base_expense_ratio")
    if base is not None and base != "":
        return _format_expense_ratio(base)
    return _format_expense_ratio(mf.get("expense_ratio"))


def _format_money_inr(value: Any, *, prefix: str = "₹") -> str | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
        if number == int(number):
            return f"{prefix}{int(number)}"
        return f"{prefix}{number:g}"
    except (TypeError, ValueError):
        return str(value).strip() or None


def _format_aum_cr(value: Any) -> str | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
        return f"₹{number:,.2f} Cr"
    except (TypeError, ValueError):
        return str(value).strip() or None


def _format_lock_in(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict):
        years = value.get("years")
        months = value.get("months")
        days = value.get("days")
        if years is None and months is None and days is None:
            return "No lock-in period"
        parts: list[str] = []
        if years:
            parts.append(f"{years} year" + ("s" if years != 1 else ""))
        if months:
            parts.append(f"{months} month" + ("s" if months != 1 else ""))
        if days:
            parts.append(f"{days} day" + ("s" if days != 1 else ""))
        return ", ".join(parts) if parts else "No lock-in period"
    text = str(value).strip()
    return text or None


def _riskometer_from_mf(mf: dict[str, Any]) -> str | None:
    stats = mf.get("return_stats")
    if isinstance(stats, list) and stats:
        risk = stats[0].get("risk")
        if risk:
            text = str(risk).strip()
            return text if "risk" in text.lower() else f"{text} Risk"
    nfo = mf.get("nfo_risk")
    if nfo:
        return str(nfo).strip()
    return None


def _format_nav(value: Any) -> str | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
        return f"₹{number:,.2f}"
    except (TypeError, ValueError):
        text = str(value).strip()
        if not text:
            return None
        return text if text.startswith("₹") else f"₹{text}"


def _fund_managers_from_mf(mf: dict[str, Any]) -> str | None:
    details = mf.get("fund_manager_details")
    names: list[str] = []
    if isinstance(details, list):
        for item in details:
            if not isinstance(item, dict):
                continue
            name = item.get("person_name") or item.get("name")
            if name:
                cleaned = str(name).strip()
                if cleaned and cleaned not in names:
                    names.append(cleaned)
    if names:
        return ", ".join(names)
    fallback = mf.get("fund_manager")
    if fallback:
        return str(fallback).strip() or None
    return None


def _tax_implication_from_mf(mf: dict[str, Any]) -> str | None:
    category_info = mf.get("category_info")
    if isinstance(category_info, dict) and category_info.get("tax_impact"):
        return str(category_info["tax_impact"]).strip() or None
    if mf.get("tax_implication"):
        return str(mf["tax_implication"]).strip() or None
    return None


def _statement_process_from_html(html: str) -> str | None:
    """Best-effort extraction; Groww scheme pages often omit this process."""
    patterns = [
        r"(?:download|get)\s+(?:account\s+)?statements?[^.?]{0,160}",
        r"capital\s+gains?\s+reports?[^.?]{0,160}",
    ]
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            snippet = re.sub(r"\s+", " ", match.group(0)).strip()
            if len(snippet) > 40:
                return snippet
    return None


def _clean_visible_text(html: str, *, max_chars: int = 20_000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text[:max_chars].strip()


def _facts_from_mf(mf: dict[str, Any], html: str) -> dict[str, Any]:
    benchmark = mf.get("benchmark_name") or mf.get("benchmark")
    isin = mf.get("isin") or mf.get("groww_scheme_code")
    stamp_duty = mf.get("stamp_duty")
    facts = {
        "expense_ratio": _expense_ratio_from_mf(mf),
        "exit_load": (str(mf["exit_load"]).strip() if mf.get("exit_load") else None),
        "min_sip": _format_money_inr(mf.get("min_sip_investment")),
        "lock_in": _format_lock_in(mf.get("lock_in")),
        "riskometer": _riskometer_from_mf(mf),
        "benchmark": (str(benchmark).strip() if benchmark else None),
        "fund_size": _format_aum_cr(mf.get("aum")),
        "statement_process": _statement_process_from_html(html),
        # Additional factual fields (not in core problem-statement list)
        "nav": _format_nav(mf.get("nav")),
        "nav_date": (str(mf["nav_date"]).strip() if mf.get("nav_date") else None),
        "isin": (str(isin).strip() if isin else None),
        "fund_manager": _fund_managers_from_mf(mf),
        "tax_implication": _tax_implication_from_mf(mf),
        "stamp_duty": (str(stamp_duty).strip() if stamp_duty else None),
        "min_lumpsum": _format_money_inr(mf.get("min_investment_amount")),
        "category": mf.get("sub_category") or mf.get("category"),
    }
    return facts


def parse_scheme(
    scheme: Scheme,
    *,
    raw_dir: Path | None = None,
    processed_dir: Path | None = None,
    write: bool = True,
) -> ParsedScheme:
    """Parse one scheme's raw HTML into processed JSON."""
    raw_dir = raw_dir or RAW_DIR
    processed_dir = processed_dir or PROCESSED_DIR
    html_path = raw_dir / f"{scheme.scheme_id}.html"
    meta = _load_meta(scheme.scheme_id, raw_dir)
    fetched_at = meta.get("fetched_at")
    source_url = meta.get("source_url") or scheme.url

    result = ParsedScheme(
        scheme_id=scheme.scheme_id,
        scheme_name=scheme.name,
        amc=scheme.amc,
        category=scheme.category,
        source_url=source_url,
        fetched_at=fetched_at,
        parsed_at=_utc_now_iso(),
    )

    if not html_path.exists():
        result.parse_status = "error"
        result.error = f"Missing raw HTML: {html_path}"
        result.missing_fields = list(CORE_FACT_FIELDS)
        logger.error(result.error)
        return result

    try:
        html = html_path.read_text(encoding="utf-8", errors="replace")
        next_data = _extract_next_data(html)
        mf = _mf_payload(next_data)
        if not mf:
            raise ValueError("Could not find mfServerSideData in __NEXT_DATA__")

        facts = _facts_from_mf(mf, html)
        # Prefer Groww scheme_name when present
        if mf.get("scheme_name"):
            result.scheme_name = str(mf["scheme_name"]).strip()
        if facts.get("category"):
            result.category = str(facts["category"])

        result.facts = {key: facts.get(key) for key in FACT_FIELDS}

        # missing_fields tracks core problem-statement fields only.
        result.missing_fields = [
            key for key in CORE_FACT_FIELDS if not result.facts.get(key)
        ]
        result.clean_text = _clean_visible_text(html)
        result.parse_status = "ok"
        logger.info(
            "Parsed %s (missing=%s)",
            scheme.scheme_id,
            ",".join(result.missing_fields) or "none",
        )
    except Exception as exc:  # noqa: BLE001 - persist parse failure for offline review
        result.parse_status = "error"
        result.error = str(exc)
        result.missing_fields = list(CORE_FACT_FIELDS)
        logger.error("Parse failed for %s: %s", scheme.scheme_id, exc)

    if write:
        processed_dir.mkdir(parents=True, exist_ok=True)
        scheme_dir = processed_dir / scheme.scheme_id
        scheme_dir.mkdir(parents=True, exist_ok=True)

        # Per-scheme folder: page.txt + facts.json together.
        page_path = scheme_dir / "page.txt"
        if result.clean_text:
            page_path.write_text(result.clean_text + "\n", encoding="utf-8")
            result.page_txt = str(page_path.relative_to(PROJECT_ROOT)).replace("\\", "/")
        else:
            result.page_txt = None

        out_path = scheme_dir / "facts.json"
        out_path.write_text(
            json.dumps(result.to_json_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return result


def parse_all(
    schemes: list[Scheme] | None = None,
    *,
    raw_dir: Path | None = None,
    processed_dir: Path | None = None,
    scheme_ids: list[str] | None = None,
) -> list[ParsedScheme]:
    """Parse all (or selected) schemes from data/raw into data/processed."""
    all_schemes = list(schemes) if schemes is not None else load_schemes()
    if scheme_ids:
        wanted = set(scheme_ids)
        all_schemes = [s for s in all_schemes if s.scheme_id in wanted]
        missing = wanted - {s.scheme_id for s in all_schemes}
        if missing:
            raise ValueError(f"Unknown scheme_id(s): {sorted(missing)}")

    results = [
        parse_scheme(scheme, raw_dir=raw_dir, processed_dir=processed_dir, write=True)
        for scheme in all_schemes
    ]
    ok = sum(1 for r in results if r.parse_status == "ok")
    logger.info("Parse complete: %s/%s ok", ok, len(results))
    return results


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Parse Groww raw HTML into data/processed/*.json"
    )
    parser.add_argument(
        "--scheme-id",
        action="append",
        dest="scheme_ids",
        help="Parse only this scheme_id (repeatable). Default: all schemes.",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    results = parse_all(scheme_ids=args.scheme_ids)
    failed = [r for r in results if r.parse_status != "ok"]
    if failed:
        for item in failed:
            logger.error("%s -> %s", item.scheme_id, item.error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
