# Mutual Fund FAQ Assistant (Facts-Only RAG)

Lightweight Retrieval-Augmented Generation assistant that answers **factual** mutual fund questions for a curated set of Groww scheme pages (HDFC + ICICI).

> **Facts-only. No investment advice.**

This project does **not** provide buy/sell recommendations, fund comparisons, or return calculations.

---

## Docs

- [Problem statement](Docs/problemstatement.md)
- [Architecture](Docs/architecture.md) — RAG flow, guardrails, response contract
- [Implementation plan](Docs/implementation-plan.md) — phases P0–P6
- [Deployment plan](Docs/deployment-plan.md) — Railway (API) + Vercel (FundFacts UI)

---

## Selected AMCs and schemes (v1)

Configured in [`src/config/schemes.yaml`](src/config/schemes.yaml) (10 Groww Direct Growth pages):

| AMC | Schemes |
| --- | --- |
| **HDFC Mutual Fund** | Mid Cap, Small Cap, Large Cap, Silver ETF FoF, Multi Cap |
| **ICICI Prudential** | Mid Cap, Small Cap, Large Cap, Silver ETF FoF, Multi Cap |

Expense ratio in the corpus matches Groww’s **on-page base** figure (exclusive of GST & statutory charges).

---

## Setup (local)

Use **Python 3.11–3.13** (recommended). Avoid 3.14 for now — some ML wheels may be missing.

```bash
# From repo root
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Windows
# cp .env.example .env   # macOS / Linux
```

Put `GROQ_API_KEY` in **repo-root** `.env` (not `src/.env`). Never commit `.env`.

Playwright browsers (needed for ingest fetch):

```bash
playwright install chromium
```

Quick config check:

```bash
pytest tests/test_schemes_config.py -q
```

---

## Offline ingest (rebuild corpus)

```bash
# Full pipeline: fetch → parse → chunk → index → verify
python -m src.ingest.run_all

# Re-parse / re-index from existing HTML (no re-fetch)
python -m src.ingest.run_all --from-stage parse

# Rebuild Chroma only (after cloning — chroma/ is not in git)
python -m src.ingest.run_all --from-stage index
```

Artifacts:

| Path | In git? | Notes |
| --- | --- | --- |
| `data/raw/`, `data/processed/`, `data/chunks/`, `data/manifest/` | Yes | Refreshed by daily Actions |
| `data/chroma/` | No | Rebuild with `--from-stage index` |

---

## Run the UI (FundFacts)

```bash
uvicorn src.app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 — API status JSON (production UI is on **Vercel**).

| Endpoint | Purpose |
| --- | --- |
| `GET /` | API status (same payload as health) |
| `POST /api/ask` | Guarded Q&A `{"question":"..."}` |
| `GET /api/health` | Health check |
| `GET /api/meta` | Covered schemes |
| `GET /static/` | Optional local FundFacts files (dev fallback) |

Stitch design exports: `stitch_fundfacts_mutual_fund_assistant/`.

---

## Daily corpus refresh (P6 task 1)

Workflow: [`.github/workflows/daily-ingest.yml`](.github/workflows/daily-ingest.yml)

- **Schedule:** `30 4 * * *` UTC (**10:00 IST**)
- **Manual:** Actions → **Daily Groww corpus ingest** → **Run workflow**
- **On success:** commits corpus text artifacts with `chore(ingest): daily corpus refresh YYYY-MM-DD`
- **On failure:** opens/comments an issue labeled `ingest-failure` (no partial commit)

Needs the repo on GitHub with Actions enabled (`contents: write`, `issues: write`).

---

## Architecture (short)

Offline: Groww pages → Playwright fetch → parse/chunk → **BGE-small** embeddings → **Chroma**.  
Online: UI → PII guard → classifier → scheme resolve → retrieve → **Groq** → validator (≤3 sentences, one Groww citation, last-updated footer).

Details: [`Docs/architecture.md`](Docs/architecture.md).

---

## Known limitations (v1)

- Corpus limited to **10** Groww Direct Growth pages (5 HDFC + 5 ICICI)
- Facts refresh only when ingest is re-run (local or daily Actions)
- Groww DOM changes can break parsers (`verify.py` is the gate)
- No live account/statement access; no suitability / tax / portfolio advice
- Answers come from the **indexed snapshot**, not a live scrape at ask-time (source link opens the live Groww page, which may have moved on)
- First factual ask after process start can be slow while the embedding model loads

---

## Deploy (Railway + Vercel)

Coding for deploy is in-repo; host steps are in [`Docs/deployment-plan.md`](Docs/deployment-plan.md).

| Piece | Path / config |
| --- | --- |
| **API image** | `Dockerfile`, `requirements-prod.txt`, `scripts/docker_entrypoint.py`, `railway.toml` |
| **CORS** | `CORS_ORIGINS` (comma-separated Vercel origins) |
| **Frontend** | `src/app/static/` — set Vercel root to this folder; env `FUNDFACHS_API_BASE` → Railway URL |
| **Config bake** | `node write-config.mjs` (Vercel build) writes `config.js` |

**Monolith (Railway only):** open the Railway domain; leave `FUNDFACHS_API_BASE` / `CORS_ORIGINS` empty.

**Split:** Vercel serves FundFacts; Railway serves `/api/*`. Set `CORS_ORIGINS` to the Vercel URL and `FUNDFACHS_API_BASE` to the Railway URL.

Prefer a Railway volume on **`/app/data/chroma`**. Secrets: `GROQ_API_KEY` on Railway only.

---

## Before first GitHub push (checklist)

1. Confirm secrets are ignored: root `.env` and `src/.env` must **not** be committed
2. `git init` (if needed) → add remote → push
3. Include corpus folders (`data/raw`, `data/processed`, `data/chunks`, `data/manifest`) so Actions and clones have a baseline
4. After push: run **Daily Groww corpus ingest** once manually to confirm the workflow is green
5. Set `GROQ_API_KEY` only in local `.env` / host secrets — never in git

---

## Status

| Phase | Status |
| --- | --- |
| P0 Foundation | Complete |
| P1 Offline corpus | Complete |
| P2 RAG core | Complete |
| P3 Guardrails | Complete |
| P4 UI | Complete (FundFacts) |
| P5 Harden + docs | Mostly complete (README expanded here) |
| P6 Task 1 Actions ingest | Done (confirm green after push) |
| P6 Task 2–3 Docker / Railway / Vercel | Code ready — follow [deployment-plan.md](Docs/deployment-plan.md) for host steps |
| P6 Task 4 README | Done (local + Actions + deploy links) |

---

## Disclaimer

**Facts-only. No investment advice.**

Responses are grounded in stored Groww scheme page content and may become outdated until the offline ingest pipeline is re-run.
