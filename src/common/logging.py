"""Lightweight project logger helper."""

from __future__ import annotations

import logging
import sys


def get_logger(name: str = "faq_rag", level: int = logging.INFO) -> logging.Logger:
    """Return a configured logger (safe to call multiple times)."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(level)
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    )
    logger.addHandler(handler)
    logger.propagate = False
    return logger
