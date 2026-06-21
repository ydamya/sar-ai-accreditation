"""
SQLite-backed vector store using sqlite-vec for semantic evidence retrieval.

This module wraps sqlite-vec into a small typed API:

    store = EvidenceVectorStore(db_path)
    store.rebuild(items)        # re-index from scratch
    store.search(query, k=4)    # nearest-k by cosine similarity
    store.is_available()        # True iff sqlite-vec + embeddings work

Each indexed item is a dict with keys:
    standard   — NEAA standard number ("1".."10") or None
    text       — the evidence snippet itself
    source     — short label (e.g. "regulation", "internal_evidence")
    extra      — opaque dict carried through to results

Items are embedded once via Ollama (using OLLAMA_EMBED_MODEL) at rebuild
time. Query embeddings are computed on the fly. If embedding fails for an
item, that item is skipped (logged); if no items can be embedded, the store
is empty and `is_available()` returns False.
"""
from __future__ import annotations
import json
import sqlite3
import struct
import time
from pathlib import Path
from typing import Any

from . import llm


def _vec_to_blob(vec: list[float]) -> bytes:
    return struct.pack(f"{len(vec)}f", *vec)


class EvidenceVectorStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._conn: sqlite3.Connection | None = None
        self._dim: int | None = None
        self._available = False
        self._init()

    # ------------------------------------------------------------------
    def _init(self) -> None:
        """Open the DB and load the sqlite-vec extension. Mark unavailable on failure."""
        try:
            import sqlite_vec  # noqa: F401
        except Exception as exc:
            print(f"[vec] sqlite-vec not installed ({exc}); semantic search disabled.")
            return
        try:
            self._conn = sqlite3.connect(str(self.db_path))
            self._conn.enable_load_extension(True)
            try:
                import sqlite_vec
                sqlite_vec.load(self._conn)
            finally:
                self._conn.enable_load_extension(False)
            # Side table for human-readable metadata; the vec table is created on rebuild.
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY,
                    standard TEXT,
                    text TEXT,
                    source TEXT,
                    extra_json TEXT
                )
                """
            )
            self._conn.commit()
            self._available = True
        except Exception as exc:
            print(f"[vec] init failed ({exc}); semantic search disabled.")
            self._conn = None
            self._available = False

    # ------------------------------------------------------------------
    def is_available(self) -> bool:
        return self._available and self._conn is not None

    # ------------------------------------------------------------------
    def rebuild(self, items: list[dict[str, Any]]) -> int:
        """Re-index from scratch. Returns the number of items indexed."""
        if not self.is_available():
            return 0
        assert self._conn is not None

        # Probe embedding dimension by embedding one item
        first_vec: list[float] | None = None
        for it in items:
            v = llm.embed(it.get("text", ""))
            if v:
                first_vec = v
                break
        if not first_vec:
            print("[vec] no items could be embedded; vector store left empty.")
            return 0
        self._dim = len(first_vec)

        # Drop and recreate the vec table at the chosen dimension.
        self._conn.execute("DROP TABLE IF EXISTS vec_items")
        self._conn.execute(f"CREATE VIRTUAL TABLE vec_items USING vec0(embedding float[{self._dim}])")
        self._conn.execute("DELETE FROM items")
        self._conn.commit()

        indexed = 0
        started = time.time()
        for idx, it in enumerate(items):
            text = (it.get("text") or "").strip()
            if not text:
                continue
            vec = llm.embed(text)
            if not vec:
                continue
            self._conn.execute(
                "INSERT INTO items (id, standard, text, source, extra_json) VALUES (?, ?, ?, ?, ?)",
                (idx, it.get("standard"), text, it.get("source", ""), json.dumps(it.get("extra", {}), ensure_ascii=False)),
            )
            self._conn.execute(
                "INSERT INTO vec_items (rowid, embedding) VALUES (?, ?)",
                (idx, _vec_to_blob(vec)),
            )
            indexed += 1
        self._conn.commit()
        print(f"[vec] indexed {indexed}/{len(items)} items in {time.time()-started:.1f}s (dim={self._dim}).")
        return indexed

    # ------------------------------------------------------------------
    def search(
        self,
        query: str,
        k: int = 4,
        standard: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Return up to `k` nearest items by cosine distance to `query`'s embedding.
        Optionally filter to a single NEAA standard.
        """
        if not self.is_available():
            return []
        qvec = llm.embed(query)
        if not qvec:
            return []
        assert self._conn is not None

        try:
            if standard is None:
                rows = self._conn.execute(
                    """
                    SELECT items.id, items.standard, items.text, items.source, items.extra_json, vec_items.distance
                    FROM vec_items
                    JOIN items ON items.id = vec_items.rowid
                    WHERE vec_items.embedding MATCH ? AND k = ?
                    ORDER BY vec_items.distance
                    """,
                    (_vec_to_blob(qvec), k),
                ).fetchall()
            else:
                # Two-stage: retrieve more candidates than k, then filter by standard.
                candidate_k = max(k * 6, 20)
                rows_all = self._conn.execute(
                    """
                    SELECT items.id, items.standard, items.text, items.source, items.extra_json, vec_items.distance
                    FROM vec_items
                    JOIN items ON items.id = vec_items.rowid
                    WHERE vec_items.embedding MATCH ? AND k = ?
                    ORDER BY vec_items.distance
                    """,
                    (_vec_to_blob(qvec), candidate_k),
                ).fetchall()
                rows = [r for r in rows_all if r[1] == standard][:k]
        except Exception as exc:
            print(f"[vec] search failed: {exc}")
            return []

        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                extra = json.loads(r[4]) if r[4] else {}
            except Exception:
                extra = {}
            out.append({
                "id": r[0],
                "standard": r[1],
                "text": r[2],
                "source": r[3],
                "distance": float(r[5]),
                # similarity score (0..1) — sqlite-vec returns L2 / cosine distance depending on type;
                # for float[N] vec0 with normalised inputs this is approximately 1 - cosine.
                "score": max(0.0, min(1.0, 1.0 - float(r[5]) / 2.0)),
                "extra": extra,
            })
        return out

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            self._available = False
