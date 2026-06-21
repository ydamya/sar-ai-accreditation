"""
Background job queue — SQLite-backed, in-process worker thread.

Why this rather than arq / Celery: institutional deployments rarely have a
Redis broker available, and the SAR pipeline is a single-process,
one-or-two-concurrent-user workload. A SQLite-backed job table plus one
worker thread inside uvicorn keeps the dependency surface small and the
ops story zero-effort: the database is just another file next to
sar_system.db, and the worker thread is bootstrapped on FastAPI startup.

Public API:
    JobService(db_path).start()         — start the worker thread
    JobService(...).enqueue(payload)    — insert a pending job, return job_id
    JobService(...).status(job_id)      — return {status, result, error, ...}
    JobService(...).list_recent(limit)  — recent jobs for the UI

A job's `result` is the full pipeline-run dict, serialised as JSON.
"""
from __future__ import annotations
import json
import sqlite3
import threading
import time
import traceback
import uuid
from typing import Any, Callable

from ..config import DB_PATH


class JobService:
    """Per-process job manager. Use the module-level `jobs` instance."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._handler: Callable[[dict[str, Any]], dict[str, Any]] | None = None
        self._db_path = str(DB_PATH)
        self._init_schema()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------
    def _init_schema(self) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    queued_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    progress TEXT,
                    payload_json TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT
                )
                """
            )
            conn.commit()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self._db_path)
        c.row_factory = sqlite3.Row
        return c

    # ------------------------------------------------------------------
    # Worker thread
    # ------------------------------------------------------------------
    def register_handler(self, fn: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        """Provide the function that will be called for each job payload."""
        self._handler = fn

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._worker_loop, daemon=True, name="sar-jobs-worker")
        self._thread.start()
        # Reap any in-flight jobs from a previous crash
        self._reap_stuck_jobs()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _reap_stuck_jobs(self) -> None:
        """If we restart while jobs were 'running', mark them failed so the UI doesn't lie."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error = COALESCE(error, '') || ' [reaped after restart]', "
                "finished_at = datetime('now') WHERE status = 'running'"
            )
            conn.commit()

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            job = self._take_next_pending()
            if job is None:
                # Wait up to 2s for a wake-up signal, then re-check.
                self._wake_event.wait(timeout=2.0)
                self._wake_event.clear()
                continue
            self._run_job(job)

    def _take_next_pending(self) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE status = 'pending' ORDER BY queued_at LIMIT 1"
            ).fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE jobs SET status = 'running', started_at = datetime('now') WHERE id = ?",
                (row["id"],),
            )
            conn.commit()
        return dict(row)

    def _run_job(self, job: dict[str, Any]) -> None:
        if self._handler is None:
            self._fail(job["id"], "No handler registered.")
            return
        try:
            payload = json.loads(job["payload_json"])
            result = self._handler(payload)
            with self._conn() as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'completed', finished_at = datetime('now'), "
                    "result_json = ?, error = NULL WHERE id = ?",
                    (json.dumps(result, ensure_ascii=False), job["id"]),
                )
                conn.commit()
        except Exception as exc:
            self._fail(job["id"], f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}")

    def _fail(self, job_id: str, error: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', finished_at = datetime('now'), error = ? WHERE id = ?",
                (error, job_id),
            )
            conn.commit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def enqueue(self, payload: dict[str, Any]) -> str:
        """
        Insert a job and return its id.

        The job's own id is injected into the stored payload as `__job_id__`
        BEFORE the row is inserted. This is essential: the worker thread is
        woken immediately and may grab the job before the caller can do
        anything else, so the id must already be in the payload by the time
        the row exists — otherwise the pipeline has no id to report progress
        against.
        """
        job_id = uuid.uuid4().hex[:12]
        payload = dict(payload)            # don't mutate the caller's dict
        payload["__job_id__"] = job_id
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO jobs (id, status, queued_at, payload_json) "
                "VALUES (?, 'pending', datetime('now'), ?)",
                (job_id, json.dumps(payload, ensure_ascii=False)),
            )
            conn.commit()
        self._wake_event.set()  # wake worker immediately
        return job_id

    def update_progress(self, job_id: str, detail: str) -> None:
        with self._conn() as conn:
            conn.execute("UPDATE jobs SET progress = ? WHERE id = ?", (detail, job_id))
            conn.commit()

    def status(self, job_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        if out.get("result_json"):
            try:
                out["result"] = json.loads(out["result_json"])
            except Exception:
                out["result"] = None
        else:
            out["result"] = None
        out.pop("result_json", None)
        return out

    def list_recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT id, status, queued_at, started_at, finished_at, progress, error "
                "FROM jobs ORDER BY queued_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


# Module-level singleton, imported from main.py
jobs = JobService()
