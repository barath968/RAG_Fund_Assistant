# Deployment Plan: FundFacts (Railway + Vercel)

Plan to ship the **entire** Mutual Fund FAQ Assistant: FastAPI RAG backend on **Railway**, latest FundFacts frontend on **Vercel**. Derived from [`architecture.md`](./architecture.md), [`implementation-plan.md`](./implementation-plan.md) P6, and the current repo layout.

> **Facts-only. No investment advice.** Deployed UI must keep the disclaimer visible; never collect PII.

---

## 1. Target architecture

```mermaid
flowchart LR
  User[Browser] --> Vercel[Vercel static FundFacts]
  Vercel -->|HTTPS JSON| Railway[Railway FastAPI]
  Railway --> Chroma[Volume: data/chroma]
  Railway --> Groq[Groq API]
  GH[GitHub Actions daily ingest] -->|commit corpus text| Repo[GitHub repo]
  Repo -->|redeploy / rebuild index| Railway
```

| Piece | Host | What ships |
| --- | --- | --- |
| **Backend** | Railway | `uvicorn src.app.main:app` — `/api/ask`, `/api/health`, `/api/meta` (+ optional same-origin UI fallback) |
| **Frontend** | Vercel | Latest FundFacts UI from `src/app/static/` (`index.html` + `app.js`) |
| **Corpus refresh** | GitHub Actions | Existing [`.github/workflows/daily-ingest.yml`](../.github/workflows/daily-ingest.yml) — commits `data/raw|processed|chunks|manifest` (not Chroma) |
| **Secrets** | Railway variables | `GROQ_API_KEY` (and optional `GROQ_MODEL`, `CORS_ORIGINS`) |

### Why split (Railway + Vercel)

- Matches the requested deploy shape and P6 “optional split.”
- Vercel is ideal for static FundFacts; Railway fits Python + persistent volume for Chroma.
- Railway can still serve `/` + `/static/*` as a fallback if Vercel is down.

### Current gap (must fix before split)

Today the UI uses **same-origin** relative URLs:

- `fetch("/api/ask")`
- `fetch("/api/meta")`

There is **no** `CORSMiddleware` and **no** configurable API base URL. A Vercel origin calling Railway will fail until Phase A below is done.

---

## 2. What is “latest frontend”

| Path | Role |
| --- | --- |
| **`src/app/static/`** | **Production FundFacts UI** — deploy this to Vercel |
| `stitch_fundfacts_mutual_fund_assistant/` | Stitch design reference only — do **not** deploy as the live app |

Files to publish on Vercel:

- `index.html`
- `app.js` (and any future static assets under the same folder)

No Node build today (Tailwind + fonts via CDN). Vercel serves these as static files.

---

## 3. Prerequisites

1. **Git remote on GitHub** (Actions ingest + Railway/Vercel git deploys need it). Repo is not required to be public.
2. Confirm `.env` / `src/.env` are gitignored and never pushed.
3. Commit baseline corpus: `data/raw/`, `data/processed/`, `data/chunks/`, `data/manifest/` (already intended in-repo).
4. Do **not** commit `data/chroma/` (gitignored; rebuild on Railway).
5. Accounts: [Railway](https://railway.com), [Vercel](https://vercel.com), Groq API key.
6. Local sanity check before cloud:
   ```bash
   python -m src.ingest.run_all --from-stage index
   uvicorn src.app.main:app --host 127.0.0.1 --port 8000
   # GET /api/health → groq_configured true; ask one factual question
   ```

---

## 4. Phase overview

| Phase | Focus | Outcome |
| --- | --- | --- |
| **A** | Split-ready code | CORS + API base URL + slim Docker + optional `requirements-prod.txt` |
| **B** | Railway backend | Live API + volume + secrets + Chroma rebuild |
| **C** | Vercel frontend | FundFacts on Vercel pointing at Railway |
| **D** | Wire + verify | End-to-end ask, health, CORS, disclaimer |
| **E** | Ops | Ingest → redeploy/index refresh; runbooks |

Do not start B until A’s exit criteria pass. Prefer B before C so Vercel has a real API URL.

---

## Phase A — Make the repo deploy-ready

**Goal:** Support cross-origin FundFacts → Railway without breaking local same-origin use.

### A1. Backend CORS

In `src/app/main.py`, add `CORSMiddleware`:

- Allow origins from env `CORS_ORIGINS` (comma-separated), e.g. `https://fundfacts.vercel.app,http://localhost:3000`
- Methods: `GET`, `POST`, `OPTIONS`
- Headers: `Content-Type` (and any others the UI sends)
- If `CORS_ORIGINS` is empty: either skip CORS (local monolith) or allow only same-origin behavior

Also update `.env.example`:

```env
CORS_ORIGINS=
# Example after Vercel: https://your-app.vercel.app
```

### A2. Frontend API base URL

In `src/app/static/app.js`, centralize API root:

```js
const API_BASE = (window.FUNDFACHS_API_BASE || "").replace(/\/$/, "");
// fetch(`${API_BASE}/api/ask`, …)
// fetch(`${API_BASE}/api/meta`)
```

Inject base URL for Vercel without a bundler — one of:

1. **Preferred for static:** small `config.js` generated/copied at deploy with `window.FUNDFACHS_API_BASE = "https://….up.railway.app";`, loaded before `app.js` in `index.html`, **or**
2. Build-time replace / Vercel env baked into a tiny `config.js` via a prebuild script.

Local/monolith: leave `FUNDFACHS_API_BASE` empty → relative `/api/*` still works.

### A3. Production dependency set (recommended)

Create `requirements-prod.txt` (or a Docker multi-stage install) that **omits** Playwright and Streamlit for the API image:

- Keep: `fastapi`, `uvicorn`, `python-dotenv`, `PyYAML`, `sentence-transformers`, `chromadb`, `groq`, `beautifulsoup4` (only if runtime needs it — ask path does not)
- Omit: `playwright`, `streamlit`, `pytest` (test-only)

Ingest stays on GitHub Actions with full `requirements.txt` + Playwright.

### A4. Dockerfile (Railway)

Add repo-root `Dockerfile` roughly:

- Base: `python:3.12-slim`
- Workdir `/app`, copy `requirements-prod.txt` (or prod subset), install
- Copy `src/`, `data/chunks/`, `data/manifest/`, `data/processed/` (and schemes yaml); **not** local `.venv` / `.env`
- At **build** time (optional but strongly recommended): pre-download `BAAI/bge-small-en-v1.5` so cold start does not pull HF weights on first ask
- `ENV CHROMA_PATH=data/chroma` `ENV EMBEDDING_MODEL=BAAI/bge-small-en-v1.5`
- Expose `$PORT` (Railway injects `PORT`)
- `CMD` example:
  ```bash
  sh -c "python -m src.ingest.run_all --from-stage index && uvicorn src.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"
  ```
  Prefer indexing in a **release/start command** or one-shot job rather than every restart if volume already has a healthy index (see B3).

Optional: `railway.toml` / start command in dashboard instead of baking index into every boot.

### A5. Health and readiness

Keep `GET /api/health` as Railway health check. Optionally extend later with `"chroma_ready": true` after collection open succeeds — not required for v1.

### Deliverables

- [x] CORS via `CORS_ORIGINS`
- [x] `API_BASE` / `FUNDFACHS_API_BASE` in static UI (`config.js` + `write-config.mjs`)
- [x] `Dockerfile` + `requirements-prod.txt` + `scripts/docker_entrypoint.py` + `railway.toml`
- [x] `.env.example` updated; `src/app/static/vercel.json` for FundFacts on Vercel

### Exit criteria

- Local: empty `API_BASE` → UI still works on `:8000`
- Local: `CORS_ORIGINS=http://127.0.0.1:5500` + static open from another origin can call `/api/ask`
- `docker build` succeeds; container answers `/api/health`

---

## Phase B — Deploy backend on Railway

**Goal:** Public HTTPS API with persistent Chroma and Groq secret.

### B1. Create project + service

1. Push repo to GitHub.
2. Railway → **New Project** → deploy from that GitHub repo (or `railway up` / MCP after link).
3. Service name suggestion: `fundfacts-api`.
4. Builder: **Dockerfile** (preferred over Nixpacks for ML deps control).

### B2. Persistent volume

| Setting | Value |
| --- | --- |
| Mount path | **`/app/data/chroma`** (preferred). If you mount all of `/app/data`, the entrypoint seeds chunks/manifest/processed from `/app/seed`. |
| Purpose | Survive restarts: `data/chroma/` (+ image keeps corpus under `/app/seed`) |

**Strategy:**

1. Image/git provides `data/chunks/`, `data/manifest/`, `data/processed/` (and optionally raw).
2. On first deploy (or when chunks change): run  
   `python -m src.ingest.run_all --from-stage index`
3. Chroma lands on the volume at `CHROMA_PATH` (default `data/chroma`).

Do **not** rely on committing binary Chroma to git.

### B3. Start / release command

**Recommended:**

- **Build:** install deps + optional HF model cache.
- **Deploy/release (once per deploy):** rebuild index if manifest/chunks changed, or always `--from-stage index` (fast for ~187 chunks).
- **Start:** `uvicorn src.app.main:app --host 0.0.0.0 --port $PORT`

Avoid Playwright in the Railway service (Actions owns fetch).

### B4. Environment variables (Railway)

| Variable | Required | Notes |
| --- | --- | --- |
| `GROQ_API_KEY` | **Yes** | Railway secret — never in git |
| `GROQ_MODEL` | No | Default `openai/gpt-oss-120b` if unset in code |
| `CHROMA_PATH` | No | Default `data/chroma` (under volume) |
| `EMBEDDING_MODEL` | No | Default `BAAI/bge-small-en-v1.5` |
| `CORS_ORIGINS` | **Yes for Vercel** | Exact Vercel URL(s), comma-separated; update after Phase C |
| `ENABLE_CLASSIFIER_LLM` | No | `1` only if you want Groq classifier fallback |
| `PORT` | Set by Railway | Do not hardcode |

### B5. Public domain

1. Railway → service → **Generate domain** (or custom domain).
2. Note base URL: `https://<service>.up.railway.app`.
3. Verify: `GET https://<service>/api/health` → `status: ok`, `groq_configured: true`.

### B6. Resource sizing (guidance)

- Embedding stack (torch + sentence-transformers + Chroma) needs **more RAM than a tiny web dyno**. Start with a plan that allows **≥2 GB RAM**; raise if OOM on model load.
- First request after cold start may be slow if the model was not baked into the image — bake weights in Docker to reduce this.
- Groq rate limits still apply (see `.env.example` comments).

### Deliverables

- [ ] Railway service from Dockerfile
- [ ] Volume on `data/`
- [ ] Secrets set; public domain live
- [ ] `/api/health`, `/api/meta`, `/api/ask` work via curl

### Exit criteria

- Factual curl to `/api/ask` returns ≤3 sentences, one Groww citation, last-updated footer
- Refusal path still works for advisory questions
- Restart preserves Chroma on the volume (health still ok without full re-ingest of Groww)

---

## Phase C — Deploy latest frontend on Vercel

**Goal:** FundFacts chat on a Vercel URL talking only to Railway APIs.

### C1. Static project layout for Vercel

Vercel root should be the static FundFacts files. Options:

| Option | Approach |
| --- | --- |
| **A (simple)** | Set Vercel **Root Directory** to `src/app/static` |
| **B (explicit)** | Add `frontend/` (or `web/`) that copies/syncs `index.html` + `app.js` (+ `config.js`) — use if you want a cleaner public surface |

Use **Option A** unless you need a separate frontend package later.

### C2. `vercel.json` (optional but useful)

At repo root or inside the static root:

```json
{
  "rewrites": [{ "source": "/(.*)", "destination": "/index.html" }]
}
```

Not strictly required for a single-page static chat (no client router today). Useful if you later add client-side paths.

Ensure `app.js` and `config.js` are published as static assets (default for HTML projects).

### C3. Inject Railway API URL

At Vercel project → **Environment Variables**:

| Name | Value | Exposure |
| --- | --- | --- |
| `FUNDFACHS_API_BASE` or `NEXT_PUBLIC_…` | `https://<railway-domain>` | Must end up in browser as `window.FUNDFACHS_API_BASE` |

Because there is no Next/Vite bundler today, wire one of:

1. **Build command** that writes `config.js`:
   ```bash
   echo "window.FUNDFACHS_API_BASE=\"$FUNDFACHS_API_BASE\";" > config.js
   ```
   and `<script src="./config.js"></script>` before `app.js` in `index.html`.
2. Or commit a `config.example.js` and generate `config.js` in CI (do not commit production URL secrets if you consider them sensitive — API is public anyway; key stays on Railway).

### C4. Create Vercel project

1. Import the same GitHub repo.
2. Framework preset: **Other**.
3. Root directory: `src/app/static` (Option A).
4. Build command: generate `config.js` (above) or leave empty if config is committed/generated otherwise.
5. Output directory: `.` (static root).
6. Deploy.

### C5. Update Railway CORS

Set Railway `CORS_ORIGINS` to the exact Vercel URL(s), e.g.:

```text
https://fundfacts-xxx.vercel.app
```

Include preview URLs only if you need preview deploys to hit production API (usually avoid; use a staging Railway env instead).

Redeploy or restart API after changing CORS.

### Deliverables

- [ ] Vercel project serving FundFacts shell
- [ ] Browser calls Railway `/api/meta` and `/api/ask` (Network tab)
- [ ] `CORS_ORIGINS` matches Vercel origin

### Exit criteria

- Opening the Vercel URL shows FundFacts + disclaimer
- Scheme chips load from `/api/meta`
- One factual ask and one refusal work end-to-end from the hosted UI

---

## Phase D — End-to-end verification checklist

Run against **production** URLs (not only local):

| # | Check | Pass if |
| --- | --- | --- |
| 1 | `GET {railway}/api/health` | `ok`, `groq_configured: true` |
| 2 | `GET {railway}/api/meta` | 10 schemes |
| 3 | `POST {railway}/api/ask` factual | Answer + citation + last-updated |
| 4 | `POST {railway}/api/ask` advisory | Refusal (`type: refusal`) |
| 5 | Vercel UI load | Disclaimer visible; no console CORS errors |
| 6 | Vercel → ask | Same as 3–4 via UI |
| 7 | Railway restart | Chroma still works (volume) |
| 8 | Mobile viewport | Chat usable (existing FundFacts CSS) |

Security / product:

- No `.env` in image or git
- No PII fields in UI
- Groq key only on Railway

---

## Phase E — Ongoing operations

### E1. Daily corpus refresh → Railway index

GitHub Actions already:

1. Fetches/parses/chunks (and builds Chroma on the runner).
2. Commits **text** artifacts only (`data/raw|processed|chunks|manifest`).
3. Does **not** push `data/chroma/`.

After a successful ingest commit lands on the branch Railway watches:

1. Railway redeploys (if auto-deploy on), **or**
2. Run a one-shot / release command: `python -m src.ingest.run_all --from-stage index` on the volume.

If auto-deploy does not re-index, add a **release phase** command on Railway so every deploy rebuilds Chroma from the new chunks (cheap for this corpus size).

### E2. Secret rotation

- Rotate `GROQ_API_KEY` in Railway variables only.
- Redeploy or restart service after rotation.

### E3. Rollback

- Railway: redeploy previous successful deployment.
- Vercel: promote previous deployment.
- Keep last-good `data/chunks` + manifest in git so index rebuild stays coherent.

### E4. Failure modes

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| CORS error in browser | `CORS_ORIGINS` mismatch | Exact Vercel origin; https; redeploy API |
| `503` / missing Groq | Secret unset | Set `GROQ_API_KEY` on Railway |
| Empty / bad answers after ingest | Chroma not rebuilt on volume | Run `--from-stage index` |
| OOM on boot | Undersized RAM / model load | Larger Railway instance; bake model in image |
| Slow first ask | Cold model load | Pre-download in Docker build |
| Ingest Actions red | Groww DOM / Playwright | Fix P1; `ingest-failure` issue; do not force empty index |

---

## 5. Recommended file additions (implementation checklist)

Phase A coding is done in-repo:

| File | Purpose | Status |
| --- | --- | --- |
| `Dockerfile` | Railway API image | Done |
| `.dockerignore` | Exclude `.venv`, `.env`, `data/chroma`, tests, stitch | Done |
| `requirements-prod.txt` | Slim API deps | Done |
| `scripts/docker_entrypoint.py` | Seed corpus + index + uvicorn | Done |
| `railway.toml` | Dockerfile builder + healthcheck | Done |
| `src/app/main.py` | CORS + `/app.js` `/config.js` routes | Done |
| `src/common/config.py` | `cors_origins` / `parse_cors_origins` | Done |
| `src/app/static/app.js` | `API_BASE` prefix | Done |
| `src/app/static/index.html` | Load `config.js` before `app.js` | Done |
| `src/app/static/config.js` | Empty base for local/monolith; Vercel overwrites | Done |
| `src/app/static/write-config.mjs` | Vercel build → `config.js` | Done |
| `src/app/static/vercel.json` | Build command + no-cache headers | Done |
| `.env.example` | `CORS_ORIGINS`, document `FUNDFACHS_API_BASE` | Done |
| `README.md` | Link to this plan | Done |

---

## 6. Alternative: monolith-only on Railway

If Vercel is deferred, deploy **only** Railway:

- Same Dockerfile + volume + `GROQ_API_KEY`
- Users open Railway domain → FastAPI serves `src/app/static/` at `/`
- No CORS / API base changes required
- Vercel can be added later by completing Phase A + C

Default product shape in README remains valid; this plan’s **preferred** target is the **split** you requested.

---

## 7. Out of scope (v1 deploy)

- Separate staging vs production Railway envs (nice-to-have after first prod)
- CDN caching of `/api/ask` (must stay dynamic)
- Baking Playwright/fetch into Railway
- Deploying Stitch HTML mocks as the live UI
- Committing Chroma binaries to git
- Custom auth / user accounts (product is facts-only, no PII)

---

## 8. Definition of done (deploy)

1. Railway serves healthy `/api/*` with Groq + Chroma on a persistent volume.
2. Vercel serves the **latest** FundFacts UI from `src/app/static/`.
3. Browser on Vercel completes factual and refusal flows against Railway with no CORS errors.
4. Disclaimer remains visible; no PII collection.
5. Daily Actions can refresh corpus text; Railway can rebuild Chroma from committed chunks.
6. README (or this doc’s “live URLs” section) records production Railway and Vercel URLs after first ship.

---

## 9. Suggested execution order (short)

1. Implement Phase A (CORS, API base, Dockerfile) → merge to GitHub.
2. Railway: volume + secrets + domain → verify API with curl.
3. Vercel: static root + `config.js` → set `CORS_ORIGINS` → verify UI.
4. Document live URLs; confirm one manual Actions ingest + Railway re-index path.

---

## Live URLs (fill in after deploy)

| Surface | URL |
| --- | --- |
| Frontend (Vercel) | _TBD_ |
| Backend (Railway) | _TBD_ |
| Health | `_TBD_/api/health` |
