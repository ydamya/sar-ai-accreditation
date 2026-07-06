# SAR · AI Platform

**AI-assisted generation of Self-Assessment Reports for NEAA doctoral-programme accreditation.**

The system produces the two artefacts a Bulgarian higher-education institution
must submit for a doctoral-programme accreditation procedure under the National
Evaluation and Accreditation Agency (NEAA / НАОА):

1. a **Microsoft Word** Self-Assessment Report following the official `Образец 1`
   layout — one analytical narrative per qualitative indicator, with evidence
   citations, SWOT, and an improvement plan;
2. the official **`Form-DP-10` Excel workbook**, with the institution's
   indicator values, reviewer scores, and seven appended sheets carrying the
   AI-generated content.

It is a single local FastAPI application: nothing leaves the machine unless an
external API endpoint or a remote LLM is explicitly configured.

---

## What it does

A run executes a 14-step pipeline:

1. **Collect** 47 quantitative N-indicators from four adapters (NACID, ERP,
   Research, Web) — local JSON by default, live HTTP when configured.
2. **Validate** the data and 45 qualitative Q-scores against business rules.
3. **Score** the programme with the official NEAA weighted formula
   (Q-score × normalised weight per criterion; criterion coefficient per
   standard; standard weight programme-wide).
4. **Aggregate** multi-year time series and graduate-employment cohorts.
5. **Retrieve evidence** — semantic search (sqlite-vec embeddings) with a
   keyword fallback — and rank it per standard.
6. **Suggest scores** — a local LLM acts as an AI reviewer, proposing a
   0/4/7/9 score with reasoning for every Q-indicator; disagreements with the
   institution's own scores are flagged.
7. **Generate narrative** — one analytical paragraph per Q-indicator (LLM,
   with a deterministic template fallback).
8. **SWOT, action plan, insights** — synthesised from the scored data; the
   action plan includes LLM-grouped cross-cutting initiatives; the insights
   service scans the whole dataset for inconsistencies and evidence gaps.
9. **Export** the DOCX (`Образец 1`) and the XLSX (`Form-DP-10` + AI sheets).

Runs execute on a background worker; the browser polls for live progress.

---

## Architecture

```
Browser (static SPA)  ──HTTP──▶  FastAPI app  ──┬──▶  Pipeline service (14 steps)
                                                │
                                                ├──▶  SQLite (projects, runs, jobs, audit)
                                                ├──▶  Background job worker thread
                                                ├──▶  Ollama LLM (qwen2.5:7b) + disk cache
                                                ├──▶  sqlite-vec vector store (evidence)
                                                ├──▶  Data adapters: NACID / ERP / Research / Web
                                                └──▶  MCP client  ──▶  MCP server (institutional data + TU-Sofia PDFs)
```

**Stack:** Python 3.11+, FastAPI, SQLite, python-docx, openpyxl, Ollama (local
LLM), sqlite-vec (semantic search), diskcache, FastMCP. Static HTML/CSS/JS
frontend, no build step.

---

## Setup

Windows PowerShell (the system is developed and tested on Windows):

```powershell
cd sar_full_system
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Optional — enable the LLM** (recommended; without it, narratives fall back to
templates). Install [Ollama](https://ollama.com), then pull the two models:

```powershell
ollama pull qwen2.5:7b        # generation model (~4.7 GB)
ollama pull nomic-embed-text  # embedding model for semantic search (~274 MB)
```

---

## Running

Minimum — just the web app:

```powershell
.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000> and click **Generate report**.

Full setup (LLM + MCP + live mock API) uses three terminals — see
[REPRODUCTION.md](REPRODUCTION.md) for the exact sequence.

To enable the LLM, set the environment variables before launching uvicorn:

```powershell
$env:USE_LLM = "true"
$env:OLLAMA_MODEL = "qwen2.5:7b"
python -m uvicorn app.main:app --reload
```

Verify what the running server picked up:

```powershell
curl http://localhost:8000/api/diag
```

---

## Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `USE_LLM` | `false` | Enable Ollama LLM generation. When off, deterministic templates are used. |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama server address. |
| `OLLAMA_MODEL` | `qwen2.5:7b` | Generation model. |
| `OLLAMA_EMBED_MODEL` | `nomic-embed-text` | Embedding model for semantic evidence search. |
| `USE_SEMANTIC_EVIDENCE` | `true` | Use sqlite-vec semantic retrieval (falls back to keyword search if the embedding model is unavailable). |
| `LLM_CACHE_ENABLED` | `true` | Cache LLM responses on disk; identical re-runs are instant. |
| `USE_JOB_QUEUE` | `true` | Run the pipeline on a background worker (`/api/run` returns a `job_id`). When `false`, runs inline. |
| `USE_MCP` | `false` | Fetch institutional data from a running MCP server instead of local JSON. |
| `MCP_SERVER_URL` | `http://localhost:8001/mcp` | MCP server address. |
| `NACID_API_URL` | *(empty)* | When set, the NACID adapter fetches over HTTP. |
| `ERP_API_URL` / `RESEARCH_API_URL` | *(empty)* | Same for the ERP and research-output adapters. |
| `DOCX_TEMPLATE_PATH` | *(empty)* | Path to an approved DOCX template. |
| `XLSX_TEMPLATE_PATH` | *(empty)* | Defaults to `data/Form-DP-10-template.xlsx`. |
| `SAR_API_KEY` | *(empty)* | When set, all `/api/*` calls require the `X-API-Key` header. |

---

## Project structure

```
sar_full_system/
├── app/
│   ├── main.py            FastAPI routes (run, jobs, downloads, reference data)
│   ├── config.py          Environment-variable configuration
│   ├── db.py              SQLite schema and connection
│   ├── repositories.py    Projects / runs persistence
│   ├── schemas.py         Pydantic models
│   ├── middleware.py      API-key middleware
│   ├── services/
│   │   ├── pipeline.py        14-step orchestration
│   │   ├── adapters.py        NACID / ERP / Research / Web data hubs
│   │   ├── rules_engine.py    NEAA weighted scoring formula
│   │   ├── validators.py      Business-rule data validation
│   │   ├── evidence.py        Evidence retrieval (semantic + keyword)
│   │   ├── vector_store.py    sqlite-vec wrapper
│   │   ├── llm.py             Ollama client + disk cache + salvage parser
│   │   ├── narrative.py       Per-Q narrative + SWOT + executive summary
│   │   ├── score_suggestion.py AI-reviewer score proposals
│   │   ├── insights.py        Cross-dataset issue detection
│   │   ├── action_plan.py     Improvement plan + cross-cutting initiatives
│   │   ├── citations.py       Inline citation registry
│   │   ├── export.py          DOCX exporter (Образец 1)
│   │   ├── xlsx_export.py     Form-DP-10 patcher + AI sheets
│   │   ├── jobs.py            SQLite-backed background job queue
│   │   ├── descriptions.py    EN/BG description resolver
│   │   ├── i18n.py            Bilingual string tables
│   │   ├── audit.py           Audit log + workflow history
│   │   └── mcp_server.py      MCP server (institutional data tools)
│   └── static/index.html  Single-page frontend
├── data/                  Standards tree, indicators, institutions, demo data
├── docs/evidence_notes.md Evidence corpus
├── examples/              Alternative datasets (strong_programme/)
├── scripts/               Data-extraction and demo-refresh scripts
├── mock_nacid_server.py   Mock external API for the live-fetch demo
├── run_mcp.py             Convenience launcher for the MCP server
└── requirements.txt
```

---

## What is real vs. illustrative

| Component | Status |
|---|---|
| 10 standards / 11 criteria / 45 Q / 47 N | **Real** — extracted from the official NEAA Form-DP-10 |
| Weighted scoring formula | **Real** — matches the form's own calculation |
| DOCX / XLSX export | **Real** — submittable artefacts |
| LLM narrative, SWOT, score suggestions, insights | **Real** — local Ollama model |
| Semantic evidence search | **Real** — sqlite-vec + nomic-embed-text |
| TU-Sofia regulatory PDFs | **Real** — fetched and cached from tu-sofia.bg |
| NACID / ERP / Research adapters | **Scaffolded** — HTTP path works; activate by setting the endpoint env vars |
| `mock_nacid_server.py` | **Illustrative** — a demo external API with made-up values |
| Authentication | **Placeholder** — single shared API key, not institutional OAuth |

---

## Regenerating the bundled data

The standards tree, indicator catalogue, and institution registry are extracted
from the official NEAA Form-DP-10 workbook. To rebuild them from a new version
of the form:

```powershell
python scripts/extract_from_form.py "<path-to-Form-DP-10.xlsx>"
python scripts/add_institution_translations.py
python scripts/seed_demo_values.py
python scripts/refresh_default_dataset.py
```

---

## Licence and scope

Built as a bachelor's-thesis prototype. Not a production institutional
deployment — see *What is real vs. illustrative* above and the limitations
discussion in the accompanying thesis document.
