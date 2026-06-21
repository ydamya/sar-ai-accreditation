from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    programme_name TEXT NOT NULL,
    institution TEXT NOT NULL,
    field_code TEXT NOT NULL,
    period TEXT NOT NULL,
    dataset_json TEXT,
    evidence_text TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL,
    generated_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    report_path TEXT NOT NULL,
    workflow_state TEXT NOT NULL DEFAULT 'draft',
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    details_json TEXT
);
CREATE TABLE IF NOT EXISTS workflow_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    actor TEXT NOT NULL,
    comment TEXT,
    occurred_at TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(id)
);
"""


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript(SCHEMA)

        project_cols = {row[1] for row in conn.execute("PRAGMA table_info(projects)").fetchall()}
        if 'dataset_json' not in project_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN dataset_json TEXT")
        if 'evidence_text' not in project_cols:
            conn.execute("ALTER TABLE projects ADD COLUMN evidence_text TEXT")

        run_cols = {row[1] for row in conn.execute("PRAGMA table_info(runs)").fetchall()}
        if 'workflow_state' not in run_cols:
            conn.execute("ALTER TABLE runs ADD COLUMN workflow_state TEXT NOT NULL DEFAULT 'draft'")

        conn.commit()


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
