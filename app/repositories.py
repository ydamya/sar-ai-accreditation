from __future__ import annotations
import json
from datetime import datetime, timezone
from .db import get_conn
from .schemas import ProjectConfig


class ProjectRepository:
    def create(self, config: ProjectConfig) -> int:
        dataset_json = None
        evidence_text = None
        if config.dataset:
            dataset_json = json.dumps(
                {
                    'primary_data': config.dataset.primary_data,
                    'standards': config.dataset.standards,
                    'time_series': config.dataset.time_series,
                    'employment_outcomes': config.dataset.employment_outcomes,
                },
                ensure_ascii=False,
            )
            evidence_text = config.dataset.evidence_text
        with get_conn() as conn:
            cur = conn.execute(
                "INSERT INTO projects (programme_name, institution, field_code, period, dataset_json, evidence_text, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    config.programme_name,
                    config.institution,
                    config.field_code,
                    config.period,
                    dataset_json,
                    evidence_text,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def list(self) -> list[dict]:
        with get_conn() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY id DESC").fetchall()
            items = []
            for row in rows:
                item = dict(row)
                item['has_custom_dataset'] = bool(item.get('dataset_json') or item.get('evidence_text'))
                items.append(item)
            return items


class RunRepository:
    def save(self, run_id: str, project_id: int, generated_at: str, payload: dict, report_path: str, workflow_state: str = "draft") -> None:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO runs (id, project_id, generated_at, payload_json, report_path, workflow_state) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, project_id, generated_at, json.dumps(payload, ensure_ascii=False), report_path, workflow_state),
            )
            conn.commit()

    def list(self) -> list[dict]:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT runs.id, runs.project_id, runs.generated_at, runs.report_path, runs.workflow_state, "
                "projects.programme_name, projects.institution "
                "FROM runs JOIN projects ON projects.id = runs.project_id "
                "ORDER BY runs.generated_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_payload(self, run_id: str) -> dict | None:
        with get_conn() as conn:
            row = conn.execute("SELECT payload_json FROM runs WHERE id = ?", (run_id,)).fetchone()
            return json.loads(row['payload_json']) if row else None

    def get_state(self, run_id: str) -> str | None:
        with get_conn() as conn:
            row = conn.execute("SELECT workflow_state FROM runs WHERE id = ?", (run_id,)).fetchone()
            return row['workflow_state'] if row else None

    def update_state(self, run_id: str, new_state: str) -> bool:
        with get_conn() as conn:
            cur = conn.execute("UPDATE runs SET workflow_state = ? WHERE id = ?", (new_state, run_id))
            conn.commit()
            return cur.rowcount > 0
