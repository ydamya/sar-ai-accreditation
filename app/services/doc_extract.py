"""
Extract reviewable evidence snippets from an uploaded institutional document
(PDF / DOCX / TXT / MD).

This is the source-agnostic evidence layer in practice: instead of typing
supporting facts by hand, the evaluator uploads the institution's own
documents (QA manual, regulations, annual report) and the system mines
candidate facts from them. It reuses the *same* heuristics the pipeline
already applies to evidence — the regulatory snippet splitter
(`adapters._split_into_article_snippets`) and the standard keyword classifier
(`EvidenceRetriever.best_standard`) — so each snippet arrives tagged with its
best-guess NEAA standard. Nothing is added automatically: the snippets are
*proposals* the human reviews, re-assigns and confirms in the builder UI.
"""
from __future__ import annotations
import io
from typing import Any

from .adapters import _split_into_article_snippets
from .evidence import EvidenceRetriever


def extract_text(filename: str, data: bytes) -> str:
    """Return the plain text of an uploaded document, by file type."""
    name = (filename or "").lower()
    if name.endswith(".docx"):
        return _from_docx(data)
    if name.endswith(".pdf"):
        return _from_pdf(data)
    # .txt / .md / .csv / unknown — treat as UTF-8 text, tolerating bad bytes.
    return data.decode("utf-8", errors="ignore")


def _from_docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts: list[str] = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    # Regulations and indicator tables often live in tables, not paragraphs.
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" — ".join(cells))
    return "\n\n".join(parts)


def _from_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    parts: list[str] = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if text.strip():
            parts.append(text.strip())
    return "\n\n".join(parts)


def extract_evidence_snippets(
    filename: str, data: bytes, max_snippets: int = 60
) -> list[dict[str, Any]]:
    """
    Parse an uploaded document into de-duplicated candidate evidence snippets,
    each tagged with its best-guess standard ("" when no keyword matches).
    """
    text = extract_text(filename, data)
    snippets = _split_into_article_snippets(text, max_snippets=max_snippets)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for snip in snippets:
        key = snip.strip()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({"standard": EvidenceRetriever.best_standard(key) or "", "text": key})
    return out
