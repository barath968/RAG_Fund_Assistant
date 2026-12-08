"""Container entrypoint: seed corpus if needed, rebuild Chroma, serve FundFacts."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

SEED_DIR = Path("/app/seed")
DATA_DIR = Path("/app/data")
CORPUS_PARTS = ("chunks", "manifest", "processed")


def _dir_nonempty(path: Path) -> bool:
    return path.is_dir() and any(path.iterdir())


def ensure_corpus_from_seed() -> None:
    """
    Railway volumes mounted at /app/data hide image layers under that path.
    Copy baked corpus from /app/seed into data/ when chunks are missing.
    Prefer mounting only /app/data/chroma when possible.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    chunks = DATA_DIR / "chunks"
    if _dir_nonempty(chunks):
        return
    if not SEED_DIR.is_dir():
        print("WARNING: no data/chunks and no /app/seed — index may fail.", flush=True)
        return
    print("Seeding data/ from /app/seed (volume overlay or fresh volume)...", flush=True)
    for name in CORPUS_PARTS:
        src = SEED_DIR / name
        dest = DATA_DIR / name
        if not src.is_dir():
            continue
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest)


def main() -> None:
    port = os.environ.get("PORT", "8000")
    skip = os.environ.get("SKIP_INDEX_ON_START", "0").strip().lower() in {
        "1",
        "true",
        "yes",
    }

    ensure_corpus_from_seed()

    if skip:
        print("Skipping index rebuild (SKIP_INDEX_ON_START set).", flush=True)
    else:
        print(
            "Rebuilding Chroma index from data/chunks (SKIP_INDEX_ON_START unset)...",
            flush=True,
        )
        # Call index module directly — avoid verify/parse (needs beautifulsoup) on boot.
        subprocess.run(
            [sys.executable, "-m", "src.ingest.index"],
            check=True,
        )

    print(f"Starting FundFacts on 0.0.0.0:{port}", flush=True)
    os.execvp(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "src.app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            port,
        ],
    )


if __name__ == "__main__":
    main()
