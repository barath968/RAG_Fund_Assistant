"""Shared ingest constants (kept free of heavy deps like BeautifulSoup / Playwright)."""

from __future__ import annotations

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
