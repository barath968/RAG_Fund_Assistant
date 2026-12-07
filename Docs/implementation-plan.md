# Implementation Plan: Mutual Fund FAQ Assistant

Phase-wise build plan derived from [`architecture.md`](./architecture.md). Follow phases in order. Do not start the next phase until the current phase’s exit criteria pass.

**Product constraints (always apply):** facts-only · ≤3 sentences · exactly one Groww citation · `Last updated from sources: <date>` · no PII · disclaimer visible · refuse advisory queries.

---

## Phase Overview

```mermaid
flowchart LR
  P0[P0 Foundation] --> P1[P1 Offline Corpus]
  P1 --> P2[P2 RAG Core]
  P2 --> P3[P3 Guardrails]
  P3 --> P4[P4 UI + Wire-up]
  P4 --> P5[P5 Harden + Docs]
  P5 --> P6[P6 Refresh + Deploy]
```

| Phase | Focus | Primary outcome |
| --- | --- | --- |
| **P0** | Foundation | Repo, config, env, README skeleton |
| **P1** | Offline corpus | 10 Groww pages → Chroma index |
| **P2** | RAG core | Retrieve + Groq answer + validator |
| **P3** | Guardrails | PII, classifier, resolver, refusals |
| **P4** | UI | Minimal chat UI end-to-end |
| **P5** | Harden | Tests, README complete, known limits |
| **P6** | Refresh + deploy | Daily ingest automation + reproducible deploy |

---

## P0 — Foundation

**Goal:** Create the project skeleton so all later work has a stable place to land.

### Tasks

1. Create repository folder layout from architecture §9 (`src/`, `data/`, `tests/`, `Docs/`).
2. Add `requirements.txt` (or `pyproject.toml`) with pinned starter deps:
   - playwright, beautifulsoup4, sentence-transformers, chromadb, groq, python-dotenv, pyyaml, fastapi/uvicorn or streamlit/gradio, pytest
3. Create `src/config/schemes.yaml` with all **10** schemes (5 HDFC + 5 ICICI) using IDs/URLs from architecture §4.1.
4. Add `.env.example` with placeholders:
   - `GROQ_API_KEY=`
   - `CHROMA_PATH=data/chroma`
   - `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` (or agreed BGE-small id)
5. Add `.gitignore` for `.env`, `data/raw/`, `data/processed/`, `data/chunks/`, Chroma persistence, `__pycache__/`, venv.
6. Write README skeleton: project title, disclaimer, setup placeholders, link to Docs.
7. Add shared helpers stubs: `src/common/config.py`, `src/common/logging.py`.

### Deliverables

- [ ] Folder structure matches architecture
- [ ] `schemes.yaml` lists 10 Groww URLs
- [ ] `.env.example` + `.gitignore`
- [ ] README skeleton with disclaimer: **Facts-only. No investment advice.**

### Exit criteria

- Fresh clone → create venv → `pip install -r requirements.txt` succeeds
- Loading `schemes.yaml` returns 10 schemes with `scheme_id`, `name`, `url`, `amc`

### Depends on

- Nothing (start here)

---

## P1 — Offline Corpus Pipeline

**Goal:** Build the Groww → Chroma offline path so factual content is stored locally.

### Tasks

1. **`fetch.py`**
   - Read schemes from `schemes.yaml`
   - Playwright-render each Groww page
   - Save raw HTML under `data/raw/{scheme_id}.html`
   - Write fetch metadata (`fetched_at`, `source_url`, status) beside each file or in a meta JSON
2. **`parse.py`**
   - Parse HTML → clean text + structured facts:
     `expense_ratio`, `exit_load`, `min_sip`, `lock_in`, `riskometer`, `benchmark`, `fund_size`, plus any statement-process text if present
   - Output per scheme folder: `data/processed/{scheme_id}/facts.json` + `page.txt` (current corpus layout)
3. **`chunk.py`** (facts-first, section-aware — grounded in `data/processed/` research)
   - **Inputs per scheme** (actual layout): `data/processed/{scheme_id}/facts.json` + `page.txt`
   - **Do not** sliding-window the whole `page.txt`. Across 10 schemes it is ~20KB / ~760–1190 lines each and is dominated by noise: Groww chrome/nav/footer, NAV history tables, holdings tables (3–172 names), return calculators/rankings, and peer-compare blocks. Raw page chunking would pollute retrieval for a facts-only product.
   - **Tier A — structured fact chunks (primary, always emit)**  
     From `facts.json` → one chunk per non-null fact key, with **natural-language text** so BGE-small matches user questions (raw values like `"0.73%"` alone embed poorly):
     - Required FAQ keys: `expense_ratio`, `exit_load`, `min_sip`, `lock_in`, `riskometer`, `benchmark`, `fund_size`
     - Useful extras already present on all 10 schemes: `nav` (+ `nav_date`), `min_lumpsum`, `tax_implication`, `stamp_duty`, `fund_manager`, `isin`
     - Skip nulls (`statement_process` is null for all 10 today); do not invent text
     - Example text: `"HDFC Mid Cap Fund Direct Growth expense ratio (Direct Plan): 0.73%."`
     - Note: `lock_in` appears only in `facts.json` (not in `page.txt`) — facts tier is mandatory for that field
   - **Tier B — selective narrative sections from `page.txt` (secondary)**  
     Extract only these labeled blocks when present; keep each as 1 chunk (split only if ≫~500 tokens):
     - `minimum_investments` — Min. 1st / 2nd / SIP lines
     - `exit_load_tax` — “Exit load, stamp duty and tax” block (scheme-specific wording)
     - `about_objective` — About blurb + Investment Objective + Fund benchmark (trim house address / phone / email — PII-adjacent)
     - Optional: FAQ answers that restate expense ratio / AUM / NAV / SIP only; **drop** FAQ answers about historic returns or “how to invest on Groww”
   - **Hard exclude from indexing:** page chrome, Login/Sign up noise, NAV-by-date tables, Holdings/sector lists, Return calculator / Returns and rankings, Compare similar funds, fund-manager “also manages these schemes” lists, site footer
   - **Metadata** per chunk = architecture §4.4 (`chunk_id`, `scheme_id`, `amc`, `scheme_name`, `section`, `text`, `source_url`, `fetched_at`); use fact key or section name as `section`; `chunk_id` like `{scheme_id}::{section}::{i}`
   - **Expected scale:** ~12–18 chunks/scheme (Tier A ≈ 12–14 + Tier B ≈ 2–4) → ~150–180 total for 10 schemes
   - Output `data/chunks/{scheme_id}.jsonl` (one JSON object per line)
4. **`index.py`**
   - Embed chunks with **BGE-small**
   - Upsert into **Chroma** with metadata filters (`scheme_id`, `amc`, `section`, `source_url`, `fetched_at`)
   - Write `data/manifest/index_manifest.json` (scheme count, embed model, last refresh date)
5. **`verify.py`**
   - Assert all 10 schemes present in raw/processed/chunks/Chroma
   - Assert required fact fields exist (or explicitly marked missing)
   - Assert every chunk has a valid Groww `source_url`
6. Add a single CLI entry (e.g. `python -m src.ingest.run_all`) to run fetch → parse → chunk → index → verify.

### Deliverables

- [x] Working offline pipeline scripts
- [x] Populated `data/raw`, `data/processed`, `data/chunks`
- [x] Chroma collection with 10 schemes
- [x] `index_manifest.json`
- [x] `verify.py` green on a full run

### Exit criteria

- `verify.py` exits 0
- Manual spot-check: expense ratio / exit load / min SIP readable in processed JSON for at least 1 HDFC and 1 ICICI scheme
- Chroma query by `scheme_id` returns relevant chunks

### Depends on

- P0 complete; Playwright browsers installed (`playwright install`)

### Risks / notes

- Groww DOM changes can break parsers → keep selectors centralized; fail loudly in `verify.py`
- Be polite with fetch rate limits (small sleep between pages)
- `page.txt` is noisy and often truncated ~20KB; chunking must prefer `facts.json` and only curated page sections (see Task 3). Do not index holdings/returns/chrome.
- `statement_process` is missing on all current schemes — `verify.py` should allow explicit missing, not fail the run

---

## P2 — RAG Core (Retrieve + Generate + Validate)

**Goal:** Answer factual questions from Chroma with a strict response contract.

### Tasks

1. **`retriever.py`** — implement the retrieval strategy below (grounded in live `data/chroma` embeddings).

   #### Retrieval strategy (from current Chroma embeddings)

   **A. What is stored today**
   - Collection: `mf_faq_chunks` under `CHROMA_PATH` (`data/chroma`)
   - Docs: **196** chunks across **10** schemes (~16–20 per scheme)
   - Model: `BAAI/bge-small-en-v1.5` → **384-d** vectors
   - Metric: **cosine** (`hnsw:space=cosine`); vectors are **L2-normalized** (norm ≈ 1.0)
   - Per-doc metadata available for filters/citations: `scheme_id`, `amc`, `scheme_name`, `section`, `source_url`, `fetched_at`
   - Sections present: Tier-A facts (`expense_ratio`, `exit_load`, `min_sip`, `lock_in`, `riskometer`, `benchmark`, `fund_size`, `nav`, `min_lumpsum`, `tax_implication`, `stamp_duty`, `fund_manager`, `isin`) + Tier-B (`minimum_investments`, `exit_load_tax`, `about_objective`, `faq`)

   **B. Query embedding**
   - Embed the user question with the **same** model: `BAAI/bge-small-en-v1.5`
   - Always use `normalize_embeddings=True` so query vectors match indexed unit-norm vectors
   - Do not switch to BGE-large for v1 (small corpus + scheme filter already keep search space tiny)

   **C. Hard metadata filter (required)**
   - Always query with `where={"scheme_id": <resolved_scheme_id>}`
   - Reason from index checks: without this, Mid Cap expense-ratio questions also retrieve Large Cap / Multi Cap chunks at ~0.09 distance (cross-scheme leak)
   - `scheme_id` comes from the scheme resolver (P3); for P2 `ask_factual(question, scheme_id)` it is passed in

   **D. Soft section routing (keyword → preferred sections)**
   - Infer intent from the question and **prefer/rerank** matching sections (soft preference beats hard-only section filter, because `faq` often correctly answers expense/NAV/AUM too)
   - Routing table:

   | Question intent keywords | Preferred `section` values |
   | --- | --- |
   | expense ratio | `expense_ratio`, `faq` |
   | exit load | `exit_load`, `exit_load_tax` |
   | min SIP / SIP amount | `min_sip`, `minimum_investments`, `faq` |
   | lock-in | `lock_in` |
   | risk / riskometer | `riskometer` |
   | benchmark | `benchmark`, `about_objective` |
   | AUM / fund size | `fund_size`, `faq` |
   | tax | `tax_implication`, `exit_load_tax` |
   | stamp duty | `stamp_duty`, `exit_load_tax` |
   | NAV | `nav`, `faq` |
   | ISIN | `isin` |
   | fund manager | `fund_manager` |
   | no keyword match | no section preference — search all sections under the scheme |

   **E. Retrieve → filter → keep**
   1. Chroma similarity search with scheme filter, `n_results=5`
   2. Drop hits with **cosine distance > 0.30** (≈ similarity < 0.70). Observed good matches are usually **0.07–0.20**
   3. **Downrank / skip `isin`** unless the question asks for ISIN (`isin` commonly intrudes in top-3 on unrelated questions because of short ID-like text + shared scheme-name wording)
   4. If section intent is known: boost hits whose `section` is in the preferred set; when distances are close, prefer structured fact sections over generic `faq`
   5. Keep **top 3** after the above (more than ~5 candidates adds noise on a ~20-chunk scheme slice)
   6. If zero hits remain → return empty evidence (caller must not invent facts)

   **F. Return shape (per hit)**
   - `chunk_id`, `text`, `section`, `scheme_id`, `source_url`, `fetched_at`
   - `distance` from Chroma (lower = better); optional `score = 1 - distance`
   - Preserve `source_url` + `fetched_at` for citation URL and `Last updated from sources:` footer in later P2 tasks
2. **`prompts.py`**
   - System prompt: facts-only, grounded on context, ≤3 sentences, no advice/comparisons/return math
3. **`generator.py`**
   - Call **Groq** model **`openai/gpt-oss-120b`** at low temperature (`≈0.1`)
   - Pass retrieved chunk text only as evidence (no live Groww / no extra tools)
   - **Account limits (respect in every call):** 30 RPM · 1K RPD · **8K TPM** · 200K TPD
   - **Token budget per RAG call (keep small):**
     - Output: `max_tokens ≈ 120` (≤3 short factual sentences; citation/footer added later by validator)
     - Input: top **3** evidence chunks only; truncate each chunk (~350 chars) so prompt stays lean under 8K TPM
     - Skip the LLM entirely when retrieval returns no evidence (fixed “cannot confirm” reply)
   - Default via `GROQ_MODEL=openai/gpt-oss-120b` (override only if needed)
4. **`validator.py`**
   - Enforce ≤3 sentences
   - Attach exactly one `citation_url` from supporting chunk
   - Append footer `Last updated from sources: <date>` from chunk/`index_manifest`
   - Strip/reject banned advisory phrases
5. **`schemas.py`**
   - Define request/response models (`type: answer | refusal`, text, citation_url, last_updated_from_sources, scheme_id)
6. Thin orchestration function `ask_factual(question, scheme_id)` for use before full guardrails exist
7. Unit tests for validator (sentence count, citation, footer)

### Deliverables

- [x] Retriever + Groq generator + validator
- [x] Programmatic factual Q&A against the index (`ask_factual`)
- [x] Validator unit tests passing

### Exit criteria

- For a known question (e.g. “What is the expense ratio of HDFC Large Cap Fund Direct Growth?”):
  - Answer ≤3 sentences
  - Exactly one Groww citation
  - Footer date present
  - Fact matches processed corpus (not invented)
  - *(Live Groq path requires `GROQ_API_KEY`; validator contract covered by unit tests + retrieve→validate smoke.)*

### Depends on

- P1 index available; `GROQ_API_KEY` set

---

## P3 — Guardrails & Routing

**Goal:** Make the online path safe and compliant before UI polish.

### Tasks

1. **`pii.py` (PII Guard)**
   - Detect PAN, Aadhaar, account-like numbers, OTP patterns, email, phone
   - Hard refuse without retrieval or LLM call
2. **`classifier.py` (Query Classifier)**
   - Rule-first labels: `factual`, `advisory`, `performance`, `pii_or_account`, `out_of_scope`
   - Optional Groq fallback only when rules are uncertain
   - Fail closed toward refusal for advisory-like ambiguity
3. **`resolver.py` (Scheme Resolver)**
   - Map fund names / aliases / AMC hints to one of 10 `scheme_id`s
   - If unresolved → out-of-scope refusal
4. **`refusal.py` (Refusal Handler)**
   - Polite facts-only wording
   - Exactly one AMFI or SEBI educational link
   - Separate templates for advisory vs performance vs out-of-scope vs PII
5. Wire full online path:
   `PII Guard → Classifier → (Refusal | Scheme Resolver → Retriever → Generator → Validator)`
6. Tests:
   - “Should I invest…?” → refusal
   - “Which fund is better?” → refusal
   - Performance query → redirect, no return calculation
   - PII sample → hard refuse
   - Factual HDFC + ICICI questions → answer path

### Deliverables

- [x] Guardrail modules
- [x] End-to-end `ask(question)` orchestration (`src/guardrails/pipeline.py`)
- [x] Classifier / refusal / PII tests (`tests/test_guardrails_p3.py`)

### Exit criteria

- Advisory and PII queries never hit grounded “as if factual” answers
- Factual in-corpus queries still pass P2 contract
- Unlisted scheme names get a clear out-of-scope refusal

### Depends on

- P2 RAG core working

---

## P4 — Minimal UI + App Wire-up

**Goal:** Ship the user-facing experience required by the problem statement.

### Tasks

1. Choose UI stack (Streamlit/Gradio recommended for speed).
2. Implement UI requirements:
   - Welcome message
   - Three example questions (clickable)
   - Persistent disclaimer: **Facts-only. No investment advice.**
   - Chat input + answer display (text, citation link, footer)
3. Optional local thread list (session-only; no login; no PII storage).
4. Wire UI to `ask(question)` from P3.
5. Optional FastAPI `/ask` + `/health` + `/meta` if API is desired alongside UI.
6. Smoke-check desktop layout; ensure no forms ask for email/phone/PAN/etc.

### Deliverables

- [ ] Runnable UI entrypoint (e.g. `streamlit run src/app/ui.py`)
- [ ] Disclaimer + welcome + 3 examples visible on first screen
- [ ] End-to-end ask from UI for factual and refusal cases

### Exit criteria

- Cold start → open UI → ask example question → valid factual response
- Ask “Which fund is better?” → refusal with educational link
- No PII collection controls present in UI

### Depends on

- P3 orchestration complete

---

## P5 — Hardening, Tests & Documentation

**Goal:** Make the project demo-ready and maintainable.

### Tasks

1. Expand golden-set tests:
   - Per-scheme spot checks for expense ratio / exit load / min SIP where available
   - Mixed HDFC + ICICI resolver cases
2. Add regression tests for response contract and refusal templates.
3. Complete README:
   - Setup (venv, Playwright, env vars, ingest command, UI command)
   - Selected AMCs and 10 schemes
   - Architecture overview (link to `architecture.md`)
   - Known limitations (from architecture §14)
   - Disclaimer snippet
4. Document re-ingest cadence (manual re-run of offline pipeline; automated cadence lands in **P6**).
5. Final manual checklist against problem-statement success criteria.

### Deliverables

- [ ] Test suite green (`pytest`)
- [ ] Complete README
- [ ] Demo script / sample questions list

### Exit criteria

- All success criteria from problem statement can be demonstrated:
  - Accurate factual retrieval
  - Facts-only adherence
  - Valid citations
  - Proper advisory refusal
  - Clean minimal UI
- Known limitations documented honestly

### Depends on

- P4 UI complete

---

## P6 — Scheduled Refresh and Deployment

**Goal:** Fresh Groww corpus on a daily cadence and a reproducible deployment with documentation.

### Tasks

1. **GitHub Actions — daily ingest** (`.github/workflows/daily-ingest.yml`)
   - Cron: `30 4 * * *` (10:00 IST) plus `workflow_dispatch` for manual runs
   - Install Python deps + Playwright browsers
   - Run full offline pipeline: `python -m src.ingest.run_all` (fetch → parse → chunk → index → verify)
   - On success, commit refreshed artifacts under the paths this repo actually uses:
     - `data/raw/`
     - `data/processed/`
     - `data/chunks/`
     - `data/chroma/` (or regenerate on deploy if Chroma is too large for git — prefer volume; see task 3)
     - `data/manifest/index_manifest.json`
   - Commit message: `chore(ingest): daily corpus refresh YYYY-MM-DD`
   - On failure: open or comment on an `ingest-failure` GitHub issue (do not invent facts; leave last-good index in place)
2. **Dockerize the app** (`Dockerfile`) — see [`deployment-plan.md`](./deployment-plan.md)
   - [x] Python slim image + `requirements-prod.txt` (no Playwright in API image)
   - [x] Pre-download embedding model at build time
   - [x] Entrypoint rebuilds Chroma; serves FastAPI (`src.app.main:app`) + static UI
3. **Deploy to Railway + Vercel** — code ready; host click-ops in [`deployment-plan.md`](./deployment-plan.md)
   - [x] CORS (`CORS_ORIGINS`) + frontend `FUNDFACHS_API_BASE` / `config.js`
   - [x] `railway.toml`, volume guidance (`/app/data/chroma`), seed corpus under `/app/seed`
   - [x] Vercel static root `src/app/static` + `write-config.mjs`
4. **README**
   - [x] Local setup, selected AMCs/schemes, architecture link, daily ingest, known limits, disclaimer
   - [x] Host-specific Docker / Railway / Vercel notes (link to deployment plan)

### Deliverables

- [x] `.github/workflows/daily-ingest.yml` added (cron `30 4 * * *` UTC / 10:00 IST + `workflow_dispatch`; commit corpus on success; `ingest-failure` issue on failure) — confirm green after first push + manual run
- [x] `Dockerfile` + entrypoint + CORS/API base for UI↔API split *(host deploy still manual)*
- [ ] Deployed environment with persistent `data/chroma` volume and `GROQ_API_KEY` secret *(Railway/Vercel dashboard)*
- [x] README covers local setup, schemes, architecture, scheduled refresh, known limits, deploy links

### Exit criteria

- Manual workflow run refreshes corpus and updates `index_manifest.json` / last-updated footer source date
- Container cold start can answer a factual example question end-to-end
- Failed ingest surfaces an `ingest-failure` issue and does not silently ship empty/broken answers as if verified
- Deployed UI still shows disclaimer; no PII collection forms

### Depends on

- P5 hardening + docs complete (or at least P1 pipeline + P4 UI stable enough to containerize)
- P1 `run_all` + `verify.py` reliable on a clean machine

### Risks / notes

- Committing full `data/chroma/` to git may be heavy; prefer regenerating index in CI/CD onto the volume, or committing only raw/processed/chunks/manifest and rebuilding Chroma on deploy
- Groww DOM changes can break fetch/parse — keep `verify.py` as the gate before commit/deploy
- Rate-limit Groq and Playwright politely; daily job should be idempotent for all 10 schemes

---

## Suggested Timeline (flexible)

| Phase | Suggested effort |
| --- | --- |
| P0 Foundation | 0.5 day |
| P1 Offline corpus | 2–3 days (parser tuning is the long pole) |
| P2 RAG core | 1–2 days |
| P3 Guardrails | 1–2 days |
| P4 UI | 0.5–1 day |
| P5 Harden + docs | 1 day |
| P6 Refresh + deploy | 1–2 days |

---

## Definition of Done (Project)

The project is done when:

1. Offline pipeline can rebuild the Chroma index for all 10 Groww schemes.
2. UI answers factual questions with ≤3 sentences, one Groww citation, and last-updated footer.
3. Advisory / comparison / PII / out-of-scope queries are refused correctly.
4. Performance queries do not compute returns; they redirect with a single link.
5. README enables a new developer to set up, ingest, and run the UI.
6. Disclaimer is always visible: **Facts-only. No investment advice.**
7. Daily (or on-demand) ingest can refresh the Groww corpus, and the app deploys reproducibly (Docker + PaaS with persistent `data/`).

---

## Working Rules While Implementing

- Keep Groww as the only corpus source (no factsheet PDF scope creep in v1).
- Prefer small PRs / commits per phase exit criteria.
- If Groww HTML changes break parsing, fix P1 selectors before changing online logic.
- Never log or store PAN, Aadhaar, account numbers, OTPs, email, or phone.
