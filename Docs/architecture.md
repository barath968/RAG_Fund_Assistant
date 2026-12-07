# Architecture: Mutual Fund FAQ Assistant (Facts-Only RAG)

This document defines the build architecture for the facts-only mutual fund FAQ assistant. It follows **mentor guidance** (Groww scheme pages as the corpus; offline ingest → Chroma; guarded online Q&A) and preserves all product requirements from [`problemstatement.md`](./problemstatement.md).

---

## 1. Design Goals

| Goal | Architectural implication |
| --- | --- |
| Facts-only answers | Classify intent before generation; refuse advisory queries |
| Source-backed responses | Cite exactly one Groww scheme URL; include last-updated footer |
| Lightweight RAG | Curated Groww corpus, local embeddings, Chroma vector store |
| No PII | Block PAN / Aadhaar / account / OTP / email / phone before retrieval |
| Accuracy over intelligence | Ground every answer in retrieved Groww chunks only |

**Disclaimer (always visible in UI):** `Facts-only. No investment advice.`

---

## 2. Source Decision (Locked)

**Corpus source = Groww scheme pages only.**

- Fetch and store content from the listed Groww URLs.
- Parse facts from that HTML, chunk, embed, and index in Chroma.
- At ask-time, retrieve from the **local Chroma index** (not live Groww).
- Cite the corresponding **Groww scheme URL** as the single citation.

Official AMC factsheet / SID / KIM PDFs are **out of scope for v1** unless explicitly added later.

---

## 3. High-Level System View

```mermaid
flowchart TB
  subgraph Offline["Offline: Corpus Build"]
    SRC[Groww scheme pages]
    F[Fetcher - Playwright]
    P[Parser / Normalizer]
    C[Section-aware Chunker]
    E[Embedding Model - BGE-small]
    VS[(Chroma Vector Store)]
    SRC --> F --> P --> C --> E --> VS
    C -.->|text + metadata| VS
  end

  subgraph Online["Online: Ask Path"]
    UI[Web UI]
    API[App / API]
    PII[PII Guard]
    QC[Query Classifier]
    SR[Scheme Resolver]
    RH[Refusal Handler]
    RET[Retriever]
    GEN[Generator - Groq LLM]
    VAL[Response Validator]
    UI --> API --> PII --> QC
    QC -->|advisory / out-of-scope| RH
    QC -->|factual| SR --> RET
    RET --> VS
    RET --> GEN --> VAL
    RH --> UI
    VAL --> UI
  end
```

---

## 4. Offline Pipeline: Corpus Build

### 4.1 Sources

The corpus is the Groww scheme pages below (HDFC from the problem statement + ICICI extension).

#### HDFC Mutual Fund (from Problem Statement)

| Scheme ID | Scheme Name | Category | Source URL |
| --- | --- | --- | --- |
| `hdfc-mid-cap` | HDFC Mid Cap Fund Direct Growth | Mid-cap | https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth |
| `hdfc-small-cap` | HDFC Small Cap Fund Direct Growth | Small-cap | https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth |
| `hdfc-large-cap` | HDFC Large Cap Fund Direct Growth | Large-cap | https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth |
| `hdfc-silver-etf-fof` | HDFC Silver ETF FoF Direct Growth | Silver ETF FoF | https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth |
| `hdfc-multi-cap` | HDFC Multi Cap Fund Direct Growth | Multi-cap | https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth |

#### ICICI Prudential Mutual Fund (added)

| Scheme ID | Scheme Name | Category | Source URL |
| --- | --- | --- | --- |
| `icici-mid-cap` | ICICI Prudential Mid Cap Direct Plan Growth | Mid-cap | https://groww.in/mutual-funds/icici-prudential-mid-cap-direct-plan-growth |
| `icici-small-cap` | ICICI Prudential Small Cap Fund Direct Growth | Small-cap | https://groww.in/mutual-funds/icici-prudential-small-cap-fund-direct-growth |
| `icici-large-cap` | ICICI Prudential Large Cap Fund Direct Growth | Large-cap | https://groww.in/mutual-funds/icici-prudential-large-cap-fund-direct-growth |
| `icici-silver-etf-fof` | ICICI Prudential Silver ETF FoF Direct Growth | Silver ETF FoF | https://groww.in/mutual-funds/icici-prudential-silver-etf-fof-direct-growth |
| `icici-multi-cap` | ICICI Prudential Multi Cap Fund Direct Growth | Multi-cap | https://groww.in/mutual-funds/icici-prudential-multi-cap-fund-direct-growth |

Scheme definitions live in `src/config/schemes.yaml` so the list can change without code changes.

### 4.2 Pipeline Stages

```mermaid
flowchart LR
  A[schemes.yaml] --> B[fetch.py]
  B --> C[parse.py]
  C --> D[chunk.py]
  D --> E[index.py]
  E --> F[verify.py]
```

| Stage | Script | Action | Output |
| --- | --- | --- | --- |
| 1 | `fetch.py` | Playwright-render each Groww URL; save raw HTML + fetch timestamp | `data/raw/*.html` + meta |
| 2 | `parse.py` | Extract clean text and structured key-value facts | `data/processed/*.json` |
| 3 | `chunk.py` | Split into section-level chunks with rich metadata | `data/chunks/*.jsonl` |
| 4 | `index.py` | Embed with BGE-small; upsert into Chroma | Chroma collection |
| 5 | `verify.py` | Sanity checks (scheme coverage, required fields, citation URLs) | report / exit code |

### 4.3 Facts to Extract (aligned with Problem Statement)

| Field | Example query |
| --- | --- |
| `expense_ratio` | Expense ratio of a scheme |
| `exit_load` | Exit load details |
| `min_sip` | Minimum SIP amount |
| `lock_in` | ELSS lock-in period (when applicable) |
| `riskometer` | Riskometer classification |
| `benchmark` | Benchmark index |
| `fund_size` | AUM / fund size (if present on page) |
| `statement_process` | How to download statements / capital gains reports |

### 4.4 Chunk Metadata Schema

```json
{
  "chunk_id": "hdfc-large-cap::expense_ratio::0",
  "scheme_id": "hdfc-large-cap",
  "amc": "hdfc",
  "scheme_name": "HDFC Large Cap Fund Direct Growth",
  "section": "expense_ratio",
  "text": "Expense ratio (Direct Plan): X.XX% ...",
  "source_url": "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
  "fetched_at": "2026-04-06T10:00:00Z"
}
```

`fetched_at` (or index manifest date) drives the response footer:  
`Last updated from sources: <date>`

---

## 5. Component Overview

| Component | Responsibility | Runs |
| --- | --- | --- |
| **Fetcher** | Download each Groww scheme page; store raw HTML with fetch timestamp | Offline |
| **Parser** | Extract clean text and structured key-value facts (expense ratio, exit load, min SIP, riskometer, benchmark, lock-in, fund size, etc.) | Offline |
| **Chunker** | Split parsed content into section-level chunks with rich metadata | Offline |
| **Embedder** | Encode chunks and queries into dense vectors using a local sentence-transformer (**BGE-small**) | Offline + online |
| **Vector Store** | Persist embeddings and metadata in **Chroma**; filtered similarity search | Both |
| **Thread Store** | Manage conversation threads in the UI session (no PII; optional local-only) | Online |
| **PII Guard** | Block PAN, Aadhaar, account numbers, OTPs, email, phone | Online |
| **Query Classifier** | Intent classification: rule-first, LLM fallback | Online |
| **Scheme Resolver** | Map query to one of the configured schemes (HDFC / ICICI list) | Online |
| **Retriever** | Metadata-filtered dense retrieval with section routing | Online |
| **Generator** | **Groq** LLM call with a strict grounding prompt | Online |
| **Response Validator** | Enforce ≤3 sentences, exactly one citation, last-updated footer | Online |
| **Refusal Handler** | Polite facts-only refusal + AMFI/SEBI educational link | Online |
| **Web UI** | Welcome message, 3 example questions, chat, disclaimer | Online |

---

## 6. Online Ask Path

```mermaid
sequenceDiagram
  participant U as User
  participant UI as Web UI
  participant G as PII Guard
  participant C as Classifier
  participant S as Scheme Resolver
  participant R as Retriever
  participant V as Chroma
  participant L as Groq LLM
  participant Val as Validator

  U->>UI: question
  UI->>G: check PII
  alt PII detected
    G-->>UI: hard refuse (do not process)
  else clean
    G->>C: classify
    alt advisory / comparison / out-of-scope
      C-->>UI: refusal + AMFI/SEBI link
    else performance query
      C-->>UI: redirect to Groww scheme / fact link only (no return math)
    else factual
      C->>S: resolve scheme
      S->>R: retrieve(question, scheme_id, section?)
      R->>V: filtered similarity search
      V-->>R: top chunks
      R->>L: grounded prompt
      L->>Val: draft answer
      Val-->>UI: ≤3 sentences + 1 Groww citation + footer
    end
  end
```

### 6.1 Query Classes

| Class | Examples | Action |
| --- | --- | --- |
| `factual` | Expense ratio, exit load, min SIP, lock-in, riskometer, benchmark | Retrieve + generate |
| `advisory` | “Should I invest…?”, “Which fund is better?” | Refusal Handler |
| `performance` | Returns, CAGR, “how has it performed?” | No calculations; short redirect with one source link |
| `pii_or_account` | PAN, OTP, account lookup | Hard refuse |
| `out_of_scope` | Schemes not in corpus / unrelated topics | Refuse with scope note |

### 6.2 Response Contract (from Problem Statement)

**Factual answer must:**

1. Be at most **3 sentences**
2. Include **exactly one** citation link (Groww scheme URL)
3. Include footer: `Last updated from sources: <date>`

**Refusal must:**

1. Be polite and clear
2. Reinforce facts-only limitation
3. Provide one educational link (AMFI or SEBI)

### 6.3 Example API Shape

**Request**

```json
{
  "question": "What is the expense ratio of HDFC Large Cap Fund Direct Growth?",
  "thread_id": "optional-local-thread"
}
```

**Factual response**

```json
{
  "type": "answer",
  "text": "The expense ratio for HDFC Large Cap Fund Direct Growth is X%. This is taken from the scheme details on Groww.",
  "citation_url": "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
  "last_updated_from_sources": "2026-04-06",
  "scheme_id": "hdfc-large-cap"
}
```

**Refusal response**

```json
{
  "type": "refusal",
  "text": "I can only share factual scheme information, not investment advice. For investor education, see AMFI resources.",
  "citation_url": "https://www.amfiindia.com/investor-corner",
  "last_updated_from_sources": null
}
```

---

## 7. User Interface (Minimal)

Required by the problem statement:

- Welcome message
- Three example questions (e.g. expense ratio, exit load, min SIP)
- Visible disclaimer: **“Facts-only. No investment advice.”**
- Chat area showing answer + citation + footer
- Optional thread list (local session only; no account login)

Must **not** collect PAN, Aadhaar, account numbers, OTPs, email, or phone.

---

## 8. Recommended Tech Stack

| Layer | Choice | Notes |
| --- | --- | --- |
| Language | Python 3.11+ | RAG tooling |
| Config | `schemes.yaml` + `.env` | Scheme list + API keys |
| Fetch | Playwright | Groww pages are JS-rendered |
| Parse | BeautifulSoup / custom extractors | Structured facts + clean text |
| Embeddings | BGE-small (sentence-transformers) | Local, offline+online |
| Vector DB | Chroma | Filtered metadata search |
| LLM | Groq | Grounded generation, low temperature |
| API / App | FastAPI (optional) + Streamlit/Gradio or lightweight web UI | Minimal surface |
| Privacy | PII regex / rule guard | Fail closed |

---

## 9. Suggested Repository Layout

```text
FAQ_RAG/
├── Docs/
│   ├── problemstatement.md
│   └── architecture.md
├── data/
│   ├── raw/                 # Groww HTML + fetch meta
│   ├── processed/           # parsed JSON facts
│   ├── chunks/              # JSONL chunks
│   └── manifest/
│       └── index_manifest.json
├── src/
│   ├── config/
│   │   └── schemes.yaml
│   ├── ingest/
│   │   ├── fetch.py
│   │   ├── parse.py
│   │   ├── chunk.py
│   │   ├── index.py
│   │   └── verify.py
│   ├── guardrails/
│   │   ├── pii.py
│   │   ├── classifier.py
│   │   └── refusal.py
│   ├── rag/
│   │   ├── resolver.py
│   │   ├── retriever.py
│   │   ├── generator.py
│   │   ├── prompts.py
│   │   └── validator.py
│   └── app/
│       ├── main.py
│       ├── ui.py
│       └── schemas.py
├── tests/
├── .env.example
├── requirements.txt
└── README.md
```

---

## 10. Prompting & Guardrails

### Generator system rules

- Answer **only** from retrieved Groww context
- Max **3 sentences**
- No buy/sell/hold advice; no fund comparisons; no return calculations
- If context is insufficient, say you cannot confirm (do not invent)
- Never request or process PII

### Validator checks

- Sentence count ≤ 3
- Exactly one `citation_url`
- Footer date present for factual answers
- Banned phrases (e.g. “you should invest”, “better fund”)

---

## 11. Privacy, Security & Compliance

| Constraint | Implementation |
| --- | --- |
| No PII collection/storage | PII Guard + no user identity DB |
| Facts-only | Classifier + refusal templates |
| No performance math | Performance class → link redirect only |
| Transparency | Groww citation + last-updated footer |
| UI disclaimer | Always visible |

---

## 12. Testing Strategy

| Layer | Coverage |
| --- | --- |
| Ingest verify | All 10 schemes fetched; required fields present |
| Classifier | Advisory / PII / factual / performance routing |
| Resolver | Correct scheme_id for HDFC and ICICI names |
| Retriever | Right section chunks for golden questions |
| Validator | 3-sentence, 1-citation, footer contract |
| UI smoke | Welcome, 3 examples, disclaimer visible |

---

## 13. Success Criteria Mapping

| Problem-statement success criterion | How architecture supports it |
| --- | --- |
| Accurate factual retrieval | Groww parse → section chunks → Chroma filters |
| Facts-only responses | Classifier + grounded Groq prompt + validator |
| Valid source citations | Chunk `source_url` → single Groww citation |
| Proper advisory refusal | Refusal Handler + AMFI/SEBI link |
| Clean minimal UI | Welcome, examples, disclaimer, chat |

---

## 14. Known Limitations (v1)

- Corpus limited to **10 Groww Direct Growth pages** (5 HDFC + 5 ICICI)
- Facts refresh only when the offline pipeline is re-run
- Groww page structure changes can break parsers (mitigate with `verify.py`)
- No live account/statement access (process explanation only)
- No suitability, tax, or portfolio advice
- Problem statement originally scoped one AMC; this architecture intentionally extends to ICICI for broader coverage

---

## 15. Implementation Phases

| Phase | Deliverable |
| --- | --- |
| **P0** | Repo layout, `schemes.yaml` (10 URLs), disclaimer, README skeleton |
| **P1** | Offline pipeline: fetch → parse → chunk → index → verify |
| **P2** | Retriever + Groq generator + response validator |
| **P3** | PII guard, classifier, scheme resolver, refusal handler |
| **P4** | Minimal UI (welcome, 3 examples, disclaimer) |
| **P5** | Golden tests + known limitations in README |

---

## 16. Summary

Build a **Groww-grounded, facts-only RAG assistant**: Playwright-fetch 10 scheme pages (HDFC + ICICI) → parse/chunk → **BGE-small** embeddings in **Chroma** → online path with PII guard, intent classification, scheme resolution, retrieval, **Groq** generation, and strict validation (≤3 sentences, one Groww citation, last-updated footer). Prioritize compliance and verifiability: **Facts-only. No investment advice.**
