"""
SAR MCP Server — exposes institutional data as MCP tools.

Start with:
    python -m app.services.mcp_server          (from sar_full_system/)

Or via the convenience script at the project root:
    python run_mcp.py

MCP clients (any MCP-compatible client / LLM agent with tool-calling) connect to:
    http://localhost:8001/mcp
"""
from __future__ import annotations
import hashlib
import io
import json
from pathlib import Path
from fastmcp import FastMCP

BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
DOCS_DIR = BASE_DIR / "docs"
CACHE_DIR = BASE_DIR / "remote_cache"
CACHE_DIR.mkdir(exist_ok=True)


# TU-Sofia regulatory documents (Technical University of Sofia)
TU_SOFIA_DOCUMENTS: dict[str, dict[str, str]] = {
    "purzadtus": {
        "title": "Правилник за устройството, работата и задачите на администрацията на ТУС (ПУРЗАДТУС)",
        "title_en": "Regulations on the structure, work and tasks of the administration of TU-Sofia",
        "url": "https://tu-sofia.bg/kcfinder-master/upload/files/%D0%9F%D0%A3%D0%A0%D0%97%D0%90%D0%94%D0%A2%D0%A3%D0%A1%20OS%2020.11.2025%20%281%29.pdf",
    },
    "purpnstus": {
        "title": "Правилник за устройството, работата и подготовката на научните степени в ТУС (ПУРПНСТУС)",
        "title_en": "Regulations on the structure, work, and preparation of scientific degrees at TU-Sofia",
        "url": "https://tu-sofia.bg/kcfinder-master/upload/files/%D0%9F%D0%A3%D0%A0%D0%9F%D0%9D%D0%A1%D0%A2%D0%A3%D0%A1%20OS%2020.11.2025_v3.pdf",
    },
    "pravilnik_ks": {
        "title": "Правилник на Контролния съвет",
        "title_en": "Regulations of the Control Council",
        "url": "https://tu-sofia.bg/kcfinder-master/upload/files/norm-dok/obshto_sab/Pravilnik-na-KS.pdf",
    },
    "pudtus": {
        "title": "Правилник за устройството и дейността на ТУС (ПУДТУС)",
        "title_en": "Regulations on the structure and activity of TU-Sofia",
        "url": "https://tu-sofia.bg/kcfinder-master/upload/files/%D0%9F%D0%A3%D0%94%D0%A2%D0%A3%D0%A1%20OS%2020.11.2025%20%281%29.pdf",
    },
}


def _cache_path(doc_key: str, suffix: str) -> Path:
    """Compute deterministic cache filename for a document key."""
    digest = hashlib.sha1(doc_key.encode("utf-8")).hexdigest()[:10]
    return CACHE_DIR / f"{doc_key}_{digest}.{suffix}"


def _fetch_pdf(url: str, cache_pdf: Path) -> bytes:
    """Download a PDF and cache it locally. Returns the bytes."""
    if cache_pdf.exists():
        return cache_pdf.read_bytes()
    import httpx
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        cache_pdf.write_bytes(r.content)
        return r.content


def _extract_text(pdf_bytes: bytes) -> str:
    """Extract plain text from PDF bytes using pypdf."""
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages: list[str] = []
    for page in reader.pages:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            pages.append("")
    return "\n\n".join(pages).strip()


def _load_document(doc_key: str) -> str:
    """Return cached text for a document, fetching + extracting if needed."""
    if doc_key not in TU_SOFIA_DOCUMENTS:
        raise ValueError(f"Unknown document key: {doc_key}")

    cache_txt = _cache_path(doc_key, "txt")
    if cache_txt.exists():
        return cache_txt.read_text(encoding="utf-8")

    cache_pdf = _cache_path(doc_key, "pdf")
    pdf_bytes = _fetch_pdf(TU_SOFIA_DOCUMENTS[doc_key]["url"], cache_pdf)
    text = _extract_text(pdf_bytes)
    cache_txt.write_text(text, encoding="utf-8")
    return text


mcp = FastMCP(
    name="SAR Data Server",
    instructions=(
        "Provides institutional data for Self-Assessment Report generation. "
        "Local data tools: get_primary_data, get_standards, get_evidence_text, "
        "search_evidence, get_indicator_summary. "
        "TU-Sofia regulatory documents: list_tu_sofia_documents, "
        "get_tu_sofia_document, search_tu_sofia_documents."
    ),
)


# ---------- Local dataset tools ----------

@mcp.tool()
def get_primary_data(source: str = "all") -> list[dict]:
    """
    Return primary N-indicator rows from the institutional data hub.

    Args:
        source: Filter by data source. One of: nacid, erp, res, web, all.
    """
    rows: list[dict] = json.loads((DATA_DIR / "primary_data.json").read_text(encoding="utf-8"))
    if source == "all":
        return rows
    return [r for r in rows if r.get("source") == source]


@mcp.tool()
def get_standards() -> list[dict]:
    """
    Return the list of NEAA standards with titles, quality scores, and indicator counts.
    """
    return json.loads((DATA_DIR / "standards.json").read_text(encoding="utf-8"))


@mcp.tool()
def get_evidence_text() -> str:
    """
    Return the full evidence notes document as plain text (Markdown bullet list).
    Used by the EvidenceRetriever to index and rank evidence for each standard.
    """
    return (DOCS_DIR / "evidence_notes.md").read_text(encoding="utf-8")


@mcp.tool()
def search_evidence(standard: str, keywords: list[str] | None = None) -> list[str]:
    """
    Search evidence notes for a given NEAA standard number.

    Args:
        standard: Standard number string, e.g. "1", "5", "10".
        keywords: Optional list of keywords to filter lines (case-insensitive).
                  If empty, returns the top 6 lines.
    """
    text = (DOCS_DIR / "evidence_notes.md").read_text(encoding="utf-8")
    lines = [line[2:] for line in text.splitlines() if line.startswith("- ")]
    if not keywords:
        return lines[:6]
    matched = [line for line in lines if any(kw.lower() in line.lower() for kw in keywords)]
    return matched[:6] if matched else lines[:6]


@mcp.tool()
def get_q_scores() -> dict:
    """
    Return the reviewer-entered Q-scores for every Q-indicator.
    Shape: {q_code: {code, standard, criterion, score (0-10), justification}}.
    """
    path = DATA_DIR / "q_scores.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@mcp.tool()
def get_time_series() -> dict:
    """
    Return the multi-year indicator time series, with annual values for
    key N-indicators across the assessment period.
    """
    path = DATA_DIR / "time_series.json"
    if not path.exists():
        return {"period_years": [], "series": {}}
    return json.loads(path.read_text(encoding="utf-8"))


@mcp.tool()
def get_employment_outcomes() -> dict:
    """
    Return graduate employment outcome survey results by cohort year, including
    breakdowns of academic career, research, industry, public sector, unemployment,
    and field-match rates.
    """
    path = DATA_DIR / "employment_outcomes.json"
    if not path.exists():
        return {"cohorts": []}
    return json.loads(path.read_text(encoding="utf-8"))


@mcp.tool()
def validate_primary_data() -> dict:
    """
    Run business-rule validation against the local primary data and standards.
    Returns a list of issues classified as errors, warnings, or info.
    """
    from .validators import DataValidator

    rows = json.loads((DATA_DIR / "primary_data.json").read_text(encoding="utf-8"))
    standards = json.loads((DATA_DIR / "standards.json").read_text(encoding="utf-8"))
    validator = DataValidator()
    issues = validator.validate(rows, standards)
    return {"summary": validator.summary(issues), "issues": issues}


@mcp.tool()
def get_indicator_summary(standard: str) -> dict:
    """
    Return a summary of N-indicators and the quality score for one standard.

    Args:
        standard: Standard number string, e.g. "1", "5".
    """
    rows: list[dict] = json.loads((DATA_DIR / "primary_data.json").read_text(encoding="utf-8"))
    standards: list[dict] = json.loads((DATA_DIR / "standards.json").read_text(encoding="utf-8"))

    std_meta = next((s for s in standards if s["standard"] == standard), {})
    std_rows = [r for r in rows if r.get("indicator", "").startswith(f"N{standard}.")]

    return {
        "standard": standard,
        "title": std_meta.get("title", ""),
        "q_score": std_meta.get("q_score"),
        "indicators": [
            {"indicator": r["indicator"], "value": r.get("display_value", r.get("value"))}
            for r in std_rows
        ],
    }


# ---------- TU-Sofia regulatory document tools ----------

@mcp.tool()
def list_tu_sofia_documents() -> list[dict]:
    """
    List the TU-Sofia regulatory documents available through this server.
    Each entry includes a key, title (Bulgarian + English), and source URL.
    """
    return [
        {
            "key": key,
            "title": meta["title"],
            "title_en": meta["title_en"],
            "url": meta["url"],
        }
        for key, meta in TU_SOFIA_DOCUMENTS.items()
    ]


@mcp.tool()
def get_tu_sofia_document(doc_key: str, max_chars: int = 20000) -> dict:
    """
    Fetch and return the extracted text of a TU-Sofia regulatory PDF.
    Downloads once and caches locally in remote_cache/.

    Args:
        doc_key: One of: purzadtus, purpnstus, pravilnik_ks, pudtus.
                 Call list_tu_sofia_documents() to see all available keys.
        max_chars: Cap the returned text length. Default 20000.
                   Use a higher value to get more content.
    """
    if doc_key not in TU_SOFIA_DOCUMENTS:
        return {
            "error": f"Unknown document key '{doc_key}'.",
            "available_keys": list(TU_SOFIA_DOCUMENTS.keys()),
        }
    meta = TU_SOFIA_DOCUMENTS[doc_key]
    text = _load_document(doc_key)
    truncated = len(text) > max_chars
    return {
        "key": doc_key,
        "title": meta["title"],
        "title_en": meta["title_en"],
        "url": meta["url"],
        "total_chars": len(text),
        "returned_chars": min(len(text), max_chars),
        "truncated": truncated,
        "text": text[:max_chars],
    }


@mcp.tool()
def search_tu_sofia_documents(
    query: str,
    doc_keys: list[str] | None = None,
    max_snippets: int = 5,
    context_chars: int = 240,
) -> list[dict]:
    """
    Full-text search across TU-Sofia regulatory documents.
    Returns matching snippets with surrounding context.

    Args:
        query: Search term (case-insensitive). Supports Bulgarian and English text.
        doc_keys: Limit search to specific documents. Default: all four.
        max_snippets: Max snippets per document. Default 5.
        context_chars: Characters of context around each match. Default 240.
    """
    if not query.strip():
        return [{"error": "Empty query."}]

    keys = doc_keys or list(TU_SOFIA_DOCUMENTS.keys())
    needle = query.lower()
    results: list[dict] = []

    for key in keys:
        if key not in TU_SOFIA_DOCUMENTS:
            continue
        try:
            text = _load_document(key)
        except Exception as exc:
            results.append({"key": key, "error": f"Failed to load: {exc}"})
            continue

        lower = text.lower()
        snippets: list[str] = []
        start = 0
        while len(snippets) < max_snippets:
            idx = lower.find(needle, start)
            if idx == -1:
                break
            left = max(0, idx - context_chars // 2)
            right = min(len(text), idx + len(query) + context_chars // 2)
            snippet = text[left:right].replace("\n", " ").strip()
            snippets.append(f"...{snippet}...")
            start = idx + len(query)

        if snippets:
            results.append({
                "key": key,
                "title": TU_SOFIA_DOCUMENTS[key]["title"],
                "match_count": len(snippets),
                "snippets": snippets,
            })

    if not results:
        return [{"query": query, "match_count": 0, "message": "No matches found."}]
    return results


@mcp.tool()
def refresh_tu_sofia_cache(doc_key: str | None = None) -> dict:
    """
    Force re-download of TU-Sofia documents (bypassing cache).

    Args:
        doc_key: Refresh a single document. If omitted, refreshes all four.
    """
    targets = [doc_key] if doc_key else list(TU_SOFIA_DOCUMENTS.keys())
    refreshed: list[str] = []
    errors: list[dict] = []
    for key in targets:
        if key not in TU_SOFIA_DOCUMENTS:
            errors.append({"key": key, "error": "unknown document key"})
            continue
        try:
            pdf_path = _cache_path(key, "pdf")
            txt_path = _cache_path(key, "txt")
            pdf_path.unlink(missing_ok=True)
            txt_path.unlink(missing_ok=True)
            _load_document(key)
            refreshed.append(key)
        except Exception as exc:
            errors.append({"key": key, "error": str(exc)})
    return {"refreshed": refreshed, "errors": errors}


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8001)
