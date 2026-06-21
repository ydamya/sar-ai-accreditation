"""Audit log service — records actions against entities for accountability."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from typing import Any
from ..db import get_conn


class AuditService:
    def record(
        self,
        actor: str,
        action: str,
        entity_type: str,
        entity_id: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO audit_log (occurred_at, actor, action, entity_type, entity_id, details_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    datetime.now(timezone.utc).isoformat(),
                    actor,
                    action,
                    entity_type,
                    entity_id,
                    json.dumps(details, ensure_ascii=False) if details else None,
                ),
            )
            conn.commit()

    def list(self, entity_type: str | None = None, entity_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        query = "SELECT * FROM audit_log"
        params: list[Any] = []
        conditions: list[str] = []
        if entity_type:
            conditions.append("entity_type = ?")
            params.append(entity_type)
        if entity_id:
            conditions.append("entity_id = ?")
            params.append(entity_id)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with get_conn() as conn:
            rows = conn.execute(query, params).fetchall()
            result: list[dict[str, Any]] = []
            for row in rows:
                item = dict(row)
                if item.get("details_json"):
                    try:
                        item["details"] = json.loads(item["details_json"])
                    except Exception:
                        item["details"] = None
                else:
                    item["details"] = None
                item.pop("details_json", None)
                result.append(item)
            return result

    def record_workflow_transition(
        self,
        run_id: str,
        from_state: str | None,
        to_state: str,
        actor: str,
        comment: str | None = None,
    ) -> None:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO workflow_history (run_id, from_state, to_state, actor, comment, occurred_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, from_state, to_state, actor, comment, datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        self.record(
            actor=actor,
            action="workflow_transition",
            entity_type="run",
            entity_id=run_id,
            details={"from": from_state, "to": to_state, "comment": comment},
        )

    def workflow_history(self, run_id: str) -> list[dict[str, Any]]:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM workflow_history WHERE run_id = ? ORDER BY id ASC", (run_id,)
            ).fetchall()
            return [dict(r) for r in rows]
