"""
Evidence retrieval — semantic search via sqlite-vec, with the original
keyword search as a graceful fallback.

The retriever exposes a uniform `search(standard, limit)` interface. Internally
it picks a strategy:

  1. If a vector store is built and queryable, use semantic similarity.
     Each standard runs a per-standard query like "Standard N — <keywords>"
     against the embedded evidence corpus.
  2. Otherwise (no sqlite-vec, no embedding model, or store is empty),
     fall back to the original Bulgarian/English keyword matcher.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
from ..config import USE_SEMANTIC_EVIDENCE, VECTOR_DB_PATH
from .vector_store import EvidenceVectorStore


@dataclass
class EvidenceItem:
    standard: str
    text: str
    score: int


class EvidenceRetriever:
    """Backwards-compatible API: `EvidenceRetriever(evidence_text).search(standard)`."""

    KEYWORDS: dict[str, list[str]] = {
        "1":  ["quality", "audit", "policy",
               "качество", "политика", "одит", "контрол", "правилник"],
        "2":  ["curriculum", "research", "study",
               "учебен", "програма", "изследван", "обучение", "научн"],
        "3":  ["student", "doctoral", "support",
               "студент", "докторант", "подкрепа", "обучаем"],
        "4":  ["admission", "graduation", "mobility",
               "прием", "дипломиране", "мобилност", "записване"],
        "5":  ["staff", "publication", "citation", "h-index",
               "персонал", "преподавател", "публикац", "цитиран", "хабилитиран", "академичен състав"],
        "6":  ["resources", "library", "database", "lecture",
               "ресурс", "библиотек", "база данни", "лекция", "материал"],
        "7":  ["information", "analysis", "management",
               "информация", "анализ", "управление", "ректор", "съвет"],
        "8":  ["public", "website", "mobility", "dissemination",
               "обществен", "уебсайт", "разпространение", "публичн"],
        "9":  ["monitoring", "review", "audit",
               "мониторинг", "преглед", "одит", "оценка"],
        "10": ["external", "quality", "action",
               "външен", "качество", "мерки", "акредитация"],
    }

    # One-line natural-language query per standard for semantic retrieval.
    SEMANTIC_QUERY_EN: dict[str, str] = {
        "1":  "quality assurance policy, audits, regulations, internal QA system",
        "2":  "programme design, curriculum, research integration in study plan",
        "3":  "student-centred learning, teaching methods, doctoral supervision and support",
        "4":  "admission, progression, defence, recognition, doctoral candidate mobility",
        "5":  "academic staff qualifications, habilitation, research output, publications, h-index",
        "6":  "learning resources, library, databases, laboratory and IT infrastructure",
        "7":  "information management system, analyses, management decisions, reporting",
        "8":  "public information, website, mobility advertising, dissemination events",
        "9":  "monitoring, internal audits, periodic review, corrective decisions",
        "10": "external evaluation, accreditation, action plan from previous review",
    }

    _SHARED_STORE: EvidenceVectorStore | None = None  # process-level singleton

    def __init__(self, evidence_text: str) -> None:
        self.lines = [line[2:] for line in evidence_text.splitlines() if line.startswith("- ")]
        self._store = self._ensure_store(self.lines)

    # ------------------------------------------------------------------
    @classmethod
    def _ensure_store(cls, lines: list[str]) -> EvidenceVectorStore | None:
        """Build / re-use a process-level vector store, indexed from the given lines."""
        if not USE_SEMANTIC_EVIDENCE:
            return None
        if cls._SHARED_STORE is not None and cls._SHARED_STORE.is_available():
            # Already indexed. Re-using the singleton avoids re-embedding on every run.
            return cls._SHARED_STORE
        try:
            store = EvidenceVectorStore(VECTOR_DB_PATH)
            if not store.is_available():
                cls._SHARED_STORE = None
                return None
            items = cls._lines_to_items(lines)
            indexed = store.rebuild(items)
            if indexed == 0:
                cls._SHARED_STORE = None
                return None
            cls._SHARED_STORE = store
            return store
        except Exception as exc:
            print(f"[evidence] semantic store build failed: {exc}; falling back to keyword search.")
            cls._SHARED_STORE = None
            return None

    @classmethod
    def reset_store(cls) -> None:
        """Invalidate the cached vector store so the next build re-embeds."""
        if cls._SHARED_STORE is not None:
            try:
                cls._SHARED_STORE.close()
            except Exception:
                pass
        cls._SHARED_STORE = None

    @classmethod
    def best_standard(cls, text: str) -> str | None:
        """Best-guess NEAA standard number for a free-text line, by keyword overlap.

        Returns None for lines that match no standard's keywords (they stay
        un-attributed and remain searchable across all standards). Shared by the
        vector-store indexer and the document-ingestion evidence extractor.
        """
        lower = text.lower()
        best_std: str | None = None
        best_hits = 0
        for std, words in cls.KEYWORDS.items():
            hits = sum(1 for kw in words if kw.lower() in lower)
            if hits > best_hits:
                best_hits = hits
                best_std = std
        return best_std

    @classmethod
    def _lines_to_items(cls, lines: list[str]) -> list[dict[str, Any]]:
        """Map raw evidence lines to vector-store items, guessing per-line standard from keywords."""
        items: list[dict[str, Any]] = []
        for line in lines:
            source = "regulation" if line.startswith("[") and "]" in line else "internal_evidence"
            items.append({
                "standard": cls.best_standard(line),
                "text": line,
                "source": source,
                "extra": {},
            })
        return items

    # ------------------------------------------------------------------
    def search(self, standard: str, limit: int = 4) -> list[dict[str, Any]]:
        """Return up to `limit` evidence items, ranked best-first."""
        if self._store is not None:
            results = self._semantic_search(standard, limit)
            if results:
                return results
        return self._keyword_search(standard, limit)

    def _semantic_search(self, standard: str, limit: int) -> list[dict[str, Any]]:
        assert self._store is not None
        query = self.SEMANTIC_QUERY_EN.get(standard, f"Standard {standard}")
        # First try filtered to this standard; if too few results, broaden.
        filtered = self._store.search(query, k=limit, standard=standard)
        if len(filtered) >= max(1, limit // 2):
            return [self._render_hit(h, standard) for h in filtered[:limit]]
        # Fall back to global retrieval — useful for cross-cutting evidence items.
        broad = self._store.search(query, k=limit * 2)
        if not broad:
            return []
        seen: set[str] = set()
        merged: list[dict[str, Any]] = []
        for hit in filtered + broad:
            if hit["text"] in seen:
                continue
            seen.add(hit["text"])
            merged.append(self._render_hit(hit, standard))
            if len(merged) >= limit:
                break
        return merged

    @staticmethod
    def _render_hit(hit: dict[str, Any], standard: str) -> dict[str, Any]:
        # Convert the 0..1 similarity into an integer score (0..10) for UI consistency
        # with the keyword retriever, which returned a small integer.
        return {
            "standard": standard,
            "text": hit["text"],
            "score": int(round(hit.get("score", 0) * 10)),
            "source": hit.get("source", ""),
            "method": "semantic",
        }

    def _keyword_search(self, standard: str, limit: int) -> list[dict[str, Any]]:
        weighted: list[EvidenceItem] = []
        for line in self.lines:
            score = sum(1 for kw in self.KEYWORDS.get(standard, []) if kw.lower() in line.lower())
            if score:
                weighted.append(EvidenceItem(standard=standard, text=line, score=score))
        if not weighted:
            weighted = [EvidenceItem(standard=standard, text=line, score=0) for line in self.lines[:limit]]
        weighted.sort(key=lambda x: (x.score, len(x.text)), reverse=True)
        return [{**i.__dict__, "method": "keyword"} for i in weighted[:limit]]
