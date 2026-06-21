from __future__ import annotations
import asyncio
import json
import re
from typing import Any
from ..config import (
    DATA_DIR,
    DOCS_DIR,
    MCP_SERVER_URL,
    NACID_API_URL,
    NACID_API_KEY,
    ERP_API_URL,
    ERP_API_KEY,
    RESEARCH_API_URL,
    RESEARCH_API_KEY,
    ADAPTER_TIMEOUT_SEC,
)
from ..schemas import ProjectDataset


_ARTICLE_PATTERN = re.compile(r"(Чл\.\s*\d+[а-я]?\.?)", re.UNICODE)


def _split_into_article_snippets(text: str, max_snippets: int = 40) -> list[str]:
    """Split a Bulgarian regulatory document into per-article snippets."""
    if not text:
        return []

    parts = _ARTICLE_PATTERN.split(text)
    snippets: list[str] = []

    if len(parts) > 2:
        for i in range(1, len(parts), 2):
            marker = parts[i].strip()
            body = parts[i + 1] if i + 1 < len(parts) else ""
            cleaned = re.sub(r"\s+", " ", body).strip()
            if not cleaned:
                continue
            snippets.append(f"{marker} {cleaned[:400]}")
            if len(snippets) >= max_snippets:
                break
        return snippets

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    for para in paragraphs:
        cleaned = re.sub(r"\s+", " ", para)
        if len(cleaned) < 60:
            continue
        snippets.append(cleaned[:400])
        if len(snippets) >= max_snippets:
            break
    return snippets


# ----------------------------------------------------------------------
# HTTP adapters with per-source response translators
# ----------------------------------------------------------------------

def _http_fetch(url: str, api_key: str, method: str = "GET", body: dict | None = None) -> Any | None:
    """Generic HTTP fetch. Returns parsed JSON or None on any failure."""
    if not url:
        return None
    try:
        import httpx
        headers = {"Accept": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        with httpx.Client(timeout=ADAPTER_TIMEOUT_SEC) as client:
            if method.upper() == "POST":
                r = client.post(url, headers=headers, json=body or {})
            else:
                r = client.get(url, headers=headers, params=body or {})
            r.raise_for_status()
            return r.json()
    except Exception:
        return None


def _translate_nacid_response(payload: Any, source_alias: str) -> list[dict[str, Any]] | None:
    """
    Translate the NACID Public API response into the row shape this system
    expects. NACID's `rvu.nacid.bg/api/RuPublic/Filtered` returns registry
    records, not pre-aggregated indicators — so this function is a stub
    that real deployments must extend with the institution's idВУ filter
    and the per-indicator aggregation logic.

    Returns None when the payload isn't recognisable, signalling that the
    caller should fall back to local data.
    """
    if not isinstance(payload, (dict, list)):
        return None
    # If the response already has the canonical {"rows": [...]} shape, pass through
    if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
        rows = payload["rows"]
        for row in rows:
            row.setdefault("source", source_alias)
        return rows
    # Otherwise we can't extract indicators without institution-specific aggregation
    return None


def _translate_generic_rows(payload: Any, source_alias: str) -> list[dict[str, Any]] | None:
    """Translator for endpoints that already return our {"rows": [...]} shape."""
    if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
        rows = payload["rows"]
        for row in rows:
            row.setdefault("source", source_alias)
        return rows
    if isinstance(payload, list):
        for row in payload:
            if isinstance(row, dict):
                row.setdefault("source", source_alias)
        return payload
    return None


class BaseAdapter:
    name = "base"
    source_alias = "base"
    env_url = ""
    env_key = ""

    def __init__(self, local_rows: list[dict[str, Any]]):
        self.local_rows = local_rows
        self.remote_rows: list[dict[str, Any]] | None = None
        if self.env_url:
            payload = _http_fetch(self.env_url, self.env_key)
            self.remote_rows = self._translate(payload)

    def _translate(self, payload: Any) -> list[dict[str, Any]] | None:
        return _translate_generic_rows(payload, self.source_alias)

    @property
    def data_source(self) -> str:
        return "remote" if self.remote_rows is not None else "local"

    def fetch(self) -> list[dict[str, Any]]:
        if self.remote_rows is not None:
            return self.remote_rows
        return [r for r in self.local_rows if r.get("source") == self.source_alias]


class NACIDAdapter(BaseAdapter):
    name = "nacid"
    source_alias = "nacid"
    env_url = NACID_API_URL
    env_key = NACID_API_KEY

    def _translate(self, payload: Any) -> list[dict[str, Any]] | None:
        return _translate_nacid_response(payload, self.source_alias)


class ERPAdapter(BaseAdapter):
    name = "erp"
    source_alias = "erp"
    env_url = ERP_API_URL
    env_key = ERP_API_KEY


class ResearchAdapter(BaseAdapter):
    name = "research"
    source_alias = "res"
    env_url = RESEARCH_API_URL
    env_key = RESEARCH_API_KEY


class WebAdapter(BaseAdapter):
    name = "web"
    source_alias = "web"
    env_url = ""
    env_key = ""


# ----------------------------------------------------------------------
# Data hubs
# ----------------------------------------------------------------------

def _load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


class LocalDataHub:
    def __init__(self, dataset: ProjectDataset | None = None) -> None:
        default_rows = _load_json(DATA_DIR / "primary_data.json", [])
        default_standards = _load_json(DATA_DIR / "standards.json", [])
        default_q_scores = _load_json(DATA_DIR / "q_scores.json", {})
        default_evidence = ""
        evidence_path = DOCS_DIR / "evidence_notes.md"
        if evidence_path.exists():
            default_evidence = evidence_path.read_text(encoding="utf-8")
        default_time_series = _load_json(DATA_DIR / "time_series.json", {"period_years": [], "series": {}})
        default_employment = _load_json(DATA_DIR / "employment_outcomes.json", {"cohorts": []})

        self.rows = dataset.primary_data if dataset and dataset.primary_data else default_rows
        self.standards = dataset.standards if dataset and dataset.standards else default_standards
        self.q_scores = dataset.q_scores if dataset and dataset.q_scores else default_q_scores
        self.evidence_text = dataset.evidence_text if dataset and dataset.evidence_text else default_evidence
        self.time_series = dataset.time_series if dataset and dataset.time_series else default_time_series
        self.employment_outcomes = dataset.employment_outcomes if dataset and dataset.employment_outcomes else default_employment

        self.adapters = {
            "nacid": NACIDAdapter(self.rows),
            "erp": ERPAdapter(self.rows),
            "research": ResearchAdapter(self.rows),
            "web": WebAdapter(self.rows),
        }

    @property
    def adapter_sources(self) -> dict[str, str]:
        return {key: adapter.data_source for key, adapter in self.adapters.items()}

    def collect_all(self) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        mapping = [("nacid", "nacid"), ("erp", "erp"), ("research", "res"), ("web", "web")]
        for adapter_key, source_alias in mapping:
            for row in self.adapters[adapter_key].fetch():
                clone = dict(row)
                clone["adapter"] = adapter_key
                clone["source"] = source_alias
                collected.append(clone)
        # Also include any rows whose source falls outside the 4 adapter buckets
        # (e.g. NACID-only fields that aren't yet wired through an adapter).
        known_sources = {"nacid", "erp", "res", "web"}
        for row in self.rows:
            if row.get("source") not in known_sources:
                clone = dict(row)
                clone.setdefault("adapter", "other")
                collected.append(clone)
        return collected


class MCPDataHub:
    """Fetches institutional data from a running SAR MCP server, with local fallback."""

    def __init__(self, dataset: ProjectDataset | None = None, language: str = "en") -> None:
        self._dataset = dataset
        self._language = language if language in ("en", "bg") else "en"
        try:
            fetched = asyncio.run(self._fetch_from_mcp())
            self.rows: list[dict[str, Any]] = fetched["rows"]
            self.standards: list[dict[str, Any]] = fetched["standards"]
            self.q_scores: dict[str, dict[str, Any]] = fetched["q_scores"]
            self.evidence_text: str = fetched["evidence_text"]
            self.time_series: dict[str, Any] = fetched["time_series"]
            self.employment_outcomes: dict[str, Any] = fetched["employment_outcomes"]
            self._source = "mcp"
        except Exception:
            fallback = LocalDataHub(dataset)
            self.rows = fallback.rows
            self.standards = fallback.standards
            self.q_scores = fallback.q_scores
            self.evidence_text = fallback.evidence_text
            self.time_series = fallback.time_series
            self.employment_outcomes = fallback.employment_outcomes
            self._source = "local-fallback"

        self.adapters = {
            "nacid": NACIDAdapter(self.rows),
            "erp": ERPAdapter(self.rows),
            "research": ResearchAdapter(self.rows),
            "web": WebAdapter(self.rows),
        }

    async def _fetch_from_mcp(self) -> dict[str, Any]:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        async with streamablehttp_client(MCP_SERVER_URL) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                rows_result = await session.call_tool("get_primary_data", {"source": "all"})
                standards_result = await session.call_tool("get_standards", {})
                evidence_result = await session.call_tool("get_evidence_text", {})

                rows = json.loads(rows_result.content[0].text)
                standards = json.loads(standards_result.content[0].text)
                base_evidence = evidence_result.content[0].text

                q_scores: dict[str, dict[str, Any]] = {}
                try:
                    q_result = await session.call_tool("get_q_scores", {})
                    q_scores = json.loads(q_result.content[0].text)
                except Exception:
                    pass

                time_series: dict[str, Any] = {"period_years": [], "series": {}}
                employment_outcomes: dict[str, Any] = {"cohorts": []}
                try:
                    ts_result = await session.call_tool("get_time_series", {})
                    time_series = json.loads(ts_result.content[0].text)
                except Exception:
                    pass
                try:
                    emp_result = await session.call_tool("get_employment_outcomes", {})
                    employment_outcomes = json.loads(emp_result.content[0].text)
                except Exception:
                    pass

                regulations_evidence = await self._fetch_tu_sofia_evidence(session)
                merged_evidence = base_evidence
                if regulations_evidence:
                    merged_evidence = (
                        f"{base_evidence}\n\n"
                        f"## TU-Sofia regulatory documents\n{regulations_evidence}"
                    )

                # User-uploaded dataset overrides anything fetched from MCP
                if self._dataset:
                    if self._dataset.primary_data:
                        rows = self._dataset.primary_data
                    if self._dataset.standards:
                        standards = self._dataset.standards
                    if self._dataset.q_scores:
                        q_scores = self._dataset.q_scores
                    if self._dataset.evidence_text:
                        merged_evidence = self._dataset.evidence_text
                        if regulations_evidence:
                            merged_evidence = (
                                f"{self._dataset.evidence_text}\n\n"
                                f"## TU-Sofia regulatory documents\n{regulations_evidence}"
                            )
                    if self._dataset.time_series:
                        time_series = self._dataset.time_series
                    if self._dataset.employment_outcomes:
                        employment_outcomes = self._dataset.employment_outcomes

                return {
                    "rows": rows,
                    "standards": standards,
                    "q_scores": q_scores,
                    "evidence_text": merged_evidence,
                    "time_series": time_series,
                    "employment_outcomes": employment_outcomes,
                }

    async def _fetch_tu_sofia_evidence(self, session: Any) -> str:
        try:
            docs_result = await session.call_tool("list_tu_sofia_documents", {})
            documents = json.loads(docs_result.content[0].text)
        except Exception:
            return ""

        title_field = "title" if self._language == "bg" else "title_en"

        lines: list[str] = []
        for doc in documents:
            try:
                doc_result = await session.call_tool(
                    "get_tu_sofia_document",
                    {"doc_key": doc["key"], "max_chars": 200000},
                )
                payload = json.loads(doc_result.content[0].text)
                text = payload.get("text", "")
            except Exception:
                continue

            label = doc.get(title_field) or doc.get("title_en") or doc.get("title", "")
            for snippet in _split_into_article_snippets(text, max_snippets=40):
                lines.append(f"- [{label}] {snippet}")

        return "\n".join(lines)

    @property
    def data_source(self) -> str:
        return self._source

    @property
    def adapter_sources(self) -> dict[str, str]:
        return {key: adapter.data_source for key, adapter in self.adapters.items()}

    def collect_all(self) -> list[dict[str, Any]]:
        collected: list[dict[str, Any]] = []
        mapping = [("nacid", "nacid"), ("erp", "erp"), ("research", "res"), ("web", "web")]
        for adapter_key, source_alias in mapping:
            for row in self.adapters[adapter_key].fetch():
                clone = dict(row)
                clone["adapter"] = adapter_key
                clone["source"] = source_alias
                collected.append(clone)
        known_sources = {"nacid", "erp", "res", "web"}
        for row in self.rows:
            if row.get("source") not in known_sources:
                clone = dict(row)
                clone.setdefault("adapter", "other")
                collected.append(clone)
        return collected
