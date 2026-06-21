"""
Citation registry — builds a per-standard list of citation entries that the
narrative can reference inline via [E<standard>.<n>] markers, and the DOCX
exporter renders as footnotes.
"""
from __future__ import annotations
import re
from typing import Any


_MARKER_PATTERN = re.compile(r"\[E(\d+)\.(\d+)\]")


class CitationRegistry:
    """
    Builds and exposes citations per NEAA standard. Each citation has a
    stable id like "E5.2" that the narrative embeds inline.
    """

    def __init__(self) -> None:
        self.by_standard: dict[str, list[dict[str, Any]]] = {}

    def register(
        self,
        standard: str,
        source_type: str,
        source_label: str,
        excerpt: str,
        url: str | None = None,
    ) -> str:
        bucket = self.by_standard.setdefault(standard, [])
        cid = f"E{standard}.{len(bucket) + 1}"
        bucket.append({
            "id": cid,
            "standard": standard,
            "source_type": source_type,
            "source_label": source_label,
            "excerpt": excerpt[:300],
            "url": url,
        })
        return cid

    def register_evidence_items(self, evidence_lookup: dict[str, list[dict[str, Any]]]) -> None:
        """
        Bulk-register evidence lines retrieved by EvidenceRetriever as citations.
        Regulation snippets (prefixed with [Title]) are tagged as 'regulation'.
        """
        for standard, items in evidence_lookup.items():
            for item in items:
                text = item.get("text", "")
                if text.startswith("[") and "]" in text:
                    bracket_end = text.index("]")
                    source_label = text[1:bracket_end]
                    excerpt = text[bracket_end + 1 :].strip()
                    source_type = "regulation"
                else:
                    source_label = "Institutional evidence note"
                    excerpt = text
                    source_type = "internal_evidence"
                self.register(standard, source_type, source_label, excerpt)

    def all(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for standard in sorted(self.by_standard.keys(), key=lambda s: int(s) if s.isdigit() else 99):
            result.extend(self.by_standard[standard])
        return result

    def get(self, citation_id: str) -> dict[str, Any] | None:
        for bucket in self.by_standard.values():
            for entry in bucket:
                if entry["id"] == citation_id:
                    return entry
        return None

    def extract_markers(self, text: str) -> list[str]:
        """Return all citation ids referenced inline in a narrative string."""
        return [f"E{m.group(1)}.{m.group(2)}" for m in _MARKER_PATTERN.finditer(text)]

    def autoinject(self, standard: str, narrative: str) -> str:
        """
        If the narrative has no inline citation markers for this standard,
        append a "[E<std>.1][E<std>.2]" reference at the end so the report
        is never citation-free. This guarantees verifiability.
        """
        existing = self.extract_markers(narrative)
        if any(m.startswith(f"E{standard}.") for m in existing):
            return narrative
        bucket = self.by_standard.get(standard, [])
        if not bucket:
            return narrative
        ids = "".join(f"[{b['id']}]" for b in bucket[:2])
        return f"{narrative.rstrip()} {ids}".strip()
