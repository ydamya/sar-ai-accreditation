# Reproduction guide

This document lets an examiner or reviewer reproduce every result the system
produces, from a clean checkout. It assumes Windows 10/11 with PowerShell.
Linux/macOS work too — replace the activation command and use `python3`.

---

## 0. Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | 3.11 or newer | `python --version` |
| Ollama | latest | Only needed for LLM-generated output. <https://ollama.com> |
| Disk space | ~6 GB | Mostly the two Ollama models |
| RAM | 8 GB minimum, 16 GB comfortable | qwen2.5:7b needs headroom |

The system runs **without** Ollama — narratives, SWOT, score suggestions, and
insights then fall back to deterministic templates. To reproduce the
AI-generated results, Ollama is required.

---

## 1. Create the environment

```powershell
cd sar_full_system
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Expected: `requirements.txt` installs FastAPI, uvicorn, python-docx, openpyxl,
diskcache, sqlite-vec, httpx, pydantic, fastmcp, mcp, pypdf without errors.

---

## 2. (Optional) Pull the Ollama models

Only needed to reproduce LLM output. Run each pull to completion — wait for
`success` before issuing the next command:

```powershell
ollama pull qwen2.5:7b
ollama pull nomic-embed-text
ollama list        # confirm both appear
```

---

## 3. Reproduce a run — three modes

### Mode A — fastest, no LLM (verifies the pipeline)

```powershell
.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>, click **Generate report**. Completes in a few
seconds. Narratives are template-generated. This verifies scoring, validation,
evidence retrieval, and both exporters.

**Expected result** with the bundled default dataset: programme score
**7.27 / 10**, 10 standards, 45 Q-indicators, 47 N-indicators, 38 action items,
a downloadable DOCX and XLSX.

### Mode B — with the LLM (reproduces the AI-generated output)

Stop uvicorn (`Ctrl+C`), then:

```powershell
$env:USE_LLM = "true"
$env:OLLAMA_MODEL = "qwen2.5:7b"
python -m uvicorn app.main:app --reload
```

Click **Generate report**. First run ~50–90 s (parallel LLM calls). The live
progress bar shows each of the 14 pipeline steps. Subsequent identical runs
return in seconds (LLM disk cache).

### Mode C — full setup (LLM + MCP + live mock API)

Three terminals, started in this order:

**Terminal 1 — mock external API:**
```powershell
cd sar_full_system
.venv\Scripts\Activate.ps1
python mock_nacid_server.py
```

**Terminal 2 — MCP server:**
```powershell
cd sar_full_system
.venv\Scripts\Activate.ps1
python -m app.services.mcp_server
```

**Terminal 3 — web app:**
```powershell
cd sar_full_system
.venv\Scripts\Activate.ps1
$env:USE_LLM = "true"
$env:OLLAMA_MODEL = "qwen2.5:7b"
$env:USE_MCP = "true"
$env:NACID_API_URL = "http://localhost:9001/api/RuPublic/Filtered"
python -m uvicorn app.main:app --reload
```

In this mode the pipeline's first step reports `Live remote adapters: nacid`,
and the NACID-sourced N-indicators take the mock server's values
(e.g. 11 habilitated staff instead of the bundled 7).

---

## 4. Verify the running configuration

```powershell
curl http://localhost:8000/api/diag
```

The JSON response shows exactly which features are active — `USE_LLM`,
`USE_MCP`, `USE_SEMANTIC_EVIDENCE`, `USE_JOB_QUEUE`, `LLM_CACHE_ENABLED`,
`OLLAMA_MODEL`, `OLLAMA_EMBED_MODEL`. Use this to confirm the environment
variables were picked up before interpreting any result.

---

## 5. Reproduce the example datasets

The `examples/strong_programme/` folder contains an alternative dataset for a
high-performing programme. In the browser, under **Custom dataset**, upload:

- `examples/strong_programme/primary_data.json` → *Primary data JSON*
- `examples/strong_programme/q_scores.json` → *Q-scores JSON*
- `examples/strong_programme/evidence_notes.md` → *Evidence notes*

Then **Generate report**. Expected programme score: **≈ 8.8 / 10** (versus
≈ 7.3 for the bundled default), with a much shorter action plan.

---

## 6. Reproduce the bundled data extraction

The standards tree, N-indicator catalogue, and institution registry are
extracted from the official NEAA Form-DP-10 workbook (`data/Form-DP-10-template.xlsx`).
To regenerate them:

```powershell
python scripts/extract_from_form.py "data/Form-DP-10-template.xlsx"
python scripts/add_institution_translations.py
python scripts/seed_demo_values.py
python scripts/refresh_default_dataset.py
```

Expected: `standards.json` (10 standards, 11 criteria, 45 Q-indicators),
`n_indicators.json` (47 N-indicators), `institutions.json` (51 HEIs).

---

## 7. Files created at runtime (safe to delete)

These are regenerated and are excluded by `.gitignore`:

| Path | What it is |
|---|---|
| `sar_system.db` | Projects, runs, jobs, audit log |
| `evidence_vectors.db` | sqlite-vec semantic index (rebuilt on first run) |
| `llm_cache/` | Cached LLM responses |
| `remote_cache/` | Cached TU-Sofia regulatory PDFs |
| `generated/` | Output DOCX and XLSX files |

To reproduce from a completely clean state, delete all of the above and
restart uvicorn.

---

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `No module named uvicorn` | Virtual environment not activated — run `.venv\Scripts\Activate.ps1`. |
| `address already in use` | A previous server is still running. `taskkill /F /IM python.exe`, then restart. |
| LLM output identical to templates | `USE_LLM` not `true`, or Ollama not running. Check `curl http://localhost:8000/api/diag` and `curl http://localhost:11434/api/tags`. |
| Evidence retrieval uses keyword not semantic | `nomic-embed-text` not pulled. Pull it, delete `evidence_vectors.db`, restart. |
| XLSX won't open in Excel | Use a freshly generated file from the latest run; old cached filenames 404. |
| Run never completes | Ollama overloaded or model not pulled. Watch the uvicorn terminal for `[llm]` lines. |
