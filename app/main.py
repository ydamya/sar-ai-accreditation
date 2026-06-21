from __future__ import annotations
import json
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from .config import STATIC_DIR, DATA_DIR, GENERATED_DIR, USE_JOB_QUEUE
from .db import init_db
from .repositories import ProjectRepository, RunRepository
from .schemas import ProjectCreate, RunResponse, WorkflowTransition, WorkflowState
from .services.pipeline import PipelineService
from .services.audit import AuditService
from .services.jobs import jobs
from .services.descriptions import desc_n, desc_q, desc_criterion
from .middleware import api_key_middleware

app = FastAPI(title="SAR AI Platform — NEAA Образец 1", version="2.1.0")
app.add_middleware(BaseHTTPMiddleware, dispatch=api_key_middleware)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

pipeline = PipelineService()
projects = ProjectRepository()
runs = RunRepository()
audit = AuditService()


VALID_TRANSITIONS: dict[str, set[str]] = {
    WorkflowState.DRAFT.value: {WorkflowState.UNDER_REVIEW.value},
    WorkflowState.UNDER_REVIEW.value: {WorkflowState.APPROVED.value, WorkflowState.REJECTED.value, WorkflowState.DRAFT.value},
    WorkflowState.REJECTED.value: {WorkflowState.DRAFT.value},
    WorkflowState.APPROVED.value: set(),
}


# ---------- Pipeline → response payload (used by both sync and async paths) ----------

def _execute_pipeline_for_job(payload: dict[str, Any]) -> dict[str, Any]:
    """Run a pipeline from a job payload (raw dict) and return the full response payload."""
    job_id = payload.pop("__job_id__", None)
    config = ProjectCreate(**payload)
    project_id = projects.create(config)
    audit.record(
        actor="system", action="project_created",
        entity_type="project", entity_id=str(project_id),
        details={"programme_name": config.programme_name},
    )
    # Forward pipeline progress milestones to the job's `progress` column
    # so the frontend's polling loop can render a live progress bar.
    def _on_progress(evt: dict[str, Any]) -> None:
        if not job_id:
            return
        try:
            import json
            jobs.update_progress(job_id, json.dumps(evt, ensure_ascii=False))
        except Exception:
            pass
    result = pipeline.run(config, progress=_on_progress)
    report_path = Path(result["report_path"])
    xlsx_path = Path(result["xlsx_path"]) if result.get("xlsx_path") else None
    response_payload = {
        "run_id": result["run_id"],
        "project_id": project_id,
        "generated_at": result["generated_at"],
        "steps": result["steps"],
        "metrics": result["metrics"],
        "rows": result["rows"],
        "sections": result["sections"],
        "swot": result["swot"],
        "report_url": f"/api/report/{report_path.name}",
        "xlsx_url": f"/api/form/{xlsx_path.name}" if xlsx_path else None,
        "evidence_index": result["evidence_index"],
        "citations": result["citations"],
        "action_plan": result["action_plan"],
        "validation_issues": result["validation_issues"],
        "time_series": result["time_series"],
        "employment_outcomes": result["employment_outcomes"],
        "score_suggestions": result.get("score_suggestions", {}),
        "insights": result.get("insights", []),
        "model": result.get("model"),
        "workflow_state": WorkflowState.DRAFT.value,
        "language": config.language,
    }
    runs.save(result["run_id"], project_id, result["generated_at"], response_payload, str(report_path), WorkflowState.DRAFT.value)
    audit.record_workflow_transition(
        run_id=result["run_id"], from_state=None,
        to_state=WorkflowState.DRAFT.value, actor="system",
        comment="Run generated.",
    )
    return response_payload


@app.on_event("startup")
def startup() -> None:
    init_db()
    jobs.register_handler(_execute_pipeline_for_job)
    jobs.start()


@app.on_event("shutdown")
def shutdown() -> None:
    jobs.stop()


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


@app.get("/builder", response_class=HTMLResponse)
def builder_page() -> str:
    """Standalone data-entry UI that generates primary_data.json / q_scores.json."""
    return (STATIC_DIR / "builder.html").read_text(encoding="utf-8")


# ---------- Health and diagnostics ----------

@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/diag")
def diag() -> dict:
    """Reports what env vars uvicorn actually picked up. For debugging only."""
    from . import config as _c
    return {
        "USE_LLM": _c.USE_LLM,
        "USE_MCP": _c.USE_MCP,
        "USE_SEMANTIC_EVIDENCE": _c.USE_SEMANTIC_EVIDENCE,
        "USE_JOB_QUEUE": _c.USE_JOB_QUEUE,
        "LLM_CACHE_ENABLED": _c.LLM_CACHE_ENABLED,
        "OLLAMA_URL": _c.OLLAMA_URL,
        "OLLAMA_MODEL": _c.OLLAMA_MODEL,
        "OLLAMA_EMBED_MODEL": _c.OLLAMA_EMBED_MODEL,
        "MCP_SERVER_URL": _c.MCP_SERVER_URL,
        "DOCX_TEMPLATE_PATH": _c.DOCX_TEMPLATE_PATH or None,
        "XLSX_TEMPLATE_PATH": _c.XLSX_TEMPLATE_PATH or None,
    }


# ---------- Reference data ----------

@app.get("/api/models")
def available_models() -> dict:
    """Generation models the user can choose for a run (installed in local Ollama).
    An empty list ⇒ the UI offers only the server default."""
    from . import config as _c
    from .services import llm
    return {"models": llm.list_models(), "default": _c.OLLAMA_MODEL}


@app.get("/api/institutions")
def list_institutions() -> list[dict]:
    path = DATA_DIR / "institutions.json"
    if not path.exists(): return []
    return json.loads(path.read_text(encoding="utf-8"))


@app.get("/api/standards")
def list_standards() -> list[dict]:
    path = DATA_DIR / "standards.json"
    if not path.exists(): return []
    standards = json.loads(path.read_text(encoding="utf-8"))
    # Attach English translations (data files hold Bulgarian only) so UI clients
    # such as the data builder can show descriptions in the selected language.
    for std in standards:
        for crit in std.get("criteria", []):
            crit["description_en"] = desc_criterion(crit, "en")
            for q in crit.get("q_indicators", []):
                q["description_en"] = desc_q(q, "en")
    return standards


@app.get("/api/n-indicators")
def list_n_indicators() -> list[dict]:
    path = DATA_DIR / "n_indicators.json"
    if not path.exists(): return []
    items = json.loads(path.read_text(encoding="utf-8"))
    for it in items:
        it["description_en"] = desc_n(it, "en")
    return items


MAX_EVIDENCE_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB


@app.post("/api/evidence/extract")
async def extract_evidence(file: UploadFile = File(...)) -> dict:
    """Mine candidate evidence snippets from an uploaded institutional document.

    Accepts PDF / DOCX / TXT / MD, splits the text into per-article/paragraph
    snippets and tags each with its best-guess NEAA standard. The snippets are
    *proposals* the evaluator reviews and confirms in the data builder — nothing
    is added to a report automatically.
    """
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file.")
    if len(data) > MAX_EVIDENCE_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 15 MB).")
    from .services.doc_extract import extract_evidence_snippets
    try:
        snippets = extract_evidence_snippets(file.filename or "", data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not read document: {exc}")
    return {"filename": file.filename, "count": len(snippets), "snippets": snippets}


# ---------- Projects ----------

@app.get("/api/projects")
def list_projects() -> list[dict]:
    return projects.list()


@app.post("/api/projects")
def create_project(payload: ProjectCreate) -> dict:
    project_id = projects.create(payload)
    audit.record(
        actor="system", action="project_created",
        entity_type="project", entity_id=str(project_id),
        details={"programme_name": payload.programme_name, "institution": payload.institution},
    )
    return {"project_id": project_id}


# ---------- Run execution ----------

@app.post("/api/run")
def run_project(payload: ProjectCreate) -> dict:
    """
    Execute a pipeline. Two modes:

      - USE_JOB_QUEUE=true  → enqueue and return {"job_id": ..., "status": "queued"}
      - USE_JOB_QUEUE=false → run inline and return the full RunResponse payload
    """
    if USE_JOB_QUEUE:
        # enqueue() injects the job's own id into the payload as __job_id__
        # before inserting the row, so the handler can report progress.
        job_id = jobs.enqueue(payload.model_dump())
        return {"job_id": job_id, "status": "queued"}
    # Inline path (legacy / debugging)
    return _execute_pipeline_for_job(payload.model_dump())


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    """Poll a background job. Frontend calls this every ~2s while running."""
    j = jobs.status(job_id)
    if j is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return j


@app.get("/api/jobs")
def list_jobs(limit: int = 20) -> list[dict]:
    return jobs.list_recent(limit=limit)


@app.get("/api/runs")
def list_runs() -> list[dict]:
    return runs.list()


@app.get("/api/run/{run_id}")
def get_run(run_id: str) -> dict:
    payload = runs.get_payload(run_id)
    if not payload:
        raise HTTPException(status_code=404, detail="Run not found")
    payload["workflow_state"] = runs.get_state(run_id) or payload.get("workflow_state", "draft")
    return payload


@app.post("/api/run/{run_id}/workflow")
def transition_workflow(run_id: str, transition: WorkflowTransition) -> dict:
    current = runs.get_state(run_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Run not found")
    new_state = transition.new_state.value
    allowed = VALID_TRANSITIONS.get(current, set())
    if new_state not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Illegal transition: {current} → {new_state}. Allowed: {sorted(allowed)}.",
        )
    runs.update_state(run_id, new_state)
    audit.record_workflow_transition(
        run_id=run_id, from_state=current, to_state=new_state,
        actor=transition.actor, comment=transition.comment,
    )
    return {"run_id": run_id, "from": current, "to": new_state}


@app.get("/api/run/{run_id}/history")
def workflow_history(run_id: str) -> list[dict]:
    if runs.get_state(run_id) is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return audit.workflow_history(run_id)


@app.get("/api/audit")
def audit_log(entity_type: str | None = None, entity_id: str | None = None, limit: int = 100) -> list[dict]:
    return audit.list(entity_type=entity_type, entity_id=entity_id, limit=limit)


# ---------- Downloads ----------

@app.get("/api/report/{filename}")
def get_report(filename: str):
    path = GENERATED_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Report not found")
    return FileResponse(
        path, filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@app.get("/api/form/{filename}")
def get_form(filename: str):
    path = GENERATED_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Form not found")
    return FileResponse(
        path, filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
