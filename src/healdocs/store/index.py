"""On-disk embedding index.

Why a single JSON file rather than ChromaDB / a vector DB:

- A typical 10K-LOC repo ends up with at most a few thousand symbol/section
  rows. A flat JSON file is faster to ship in a GitHub Action runner than
  bootstrapping ChromaDB on every job.
- Cosine top-K with NumPy on a few thousand rows is sub-millisecond. We do
  not need ANN; exact search is fine at this scale.
- Incremental updates rewrite only the rows whose content hash changed. The
  index is keyed by stable identifiers (`symbol_qualified_name`, `section_id`),
  so a moved file invalidates exactly the rows that moved.

Trade-off: at very large repos (≫50K LOC) the JSON file becomes unwieldy.
The Action documents that as an explicit out-of-scope and points users at a
ChromaDB-backed store as the next migration.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from ..models import IndexEntry


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class EmbeddingIndex:
    """Flat-file embedding index: one JSON object per logical row."""

    def __init__(self, path: Path):
        self._path = path
        self._entries: dict[str, IndexEntry] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return
        for raw in data.get("entries", []):
            entry = IndexEntry.model_validate(raw)
            self._entries[self._composite_key(entry.kind, entry.key)] = entry

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "entries": [e.model_dump() for e in self._entries.values()],
        }
        self._path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @staticmethod
    def _composite_key(kind: str, key: str) -> str:
        return f"{kind}:{key}"

    def upsert(self, *, kind: str, key: str, embedding: list[float], extra: dict[str, str] | None = None) -> None:
        self._entries[self._composite_key(kind, key)] = IndexEntry(
            kind=kind, key=key, embedding=embedding, extra=extra or {}
        )

    def get(self, *, kind: str, key: str) -> IndexEntry | None:
        return self._entries.get(self._composite_key(kind, key))

    def delete(self, *, kind: str, key: str) -> bool:
        composite = self._composite_key(kind, key)
        if composite in self._entries:
            del self._entries[composite]
            return True
        return False

    def all_of_kind(self, kind: str) -> list[IndexEntry]:
        return [e for e in self._entries.values() if e.kind == kind]

    def __len__(self) -> int:
        return len(self._entries)

    def search(
        self,
        query_embedding: list[float],
        *,
        kind: str,
        top_k: int = 5,
    ) -> list[tuple[IndexEntry, float]]:
        """Cosine top-K over a single kind. Linear scan; fast enough at this scale."""
        candidates = self.all_of_kind(kind)
        if not candidates:
            return []
        q = np.asarray(query_embedding, dtype=np.float64)
        q_norm = float(np.linalg.norm(q)) or 1.0
        scored: list[tuple[IndexEntry, float]] = []
        for entry in candidates:
            v = np.asarray(entry.embedding, dtype=np.float64)
            v_norm = float(np.linalg.norm(v)) or 1.0
            sim = float(np.dot(q, v) / (q_norm * v_norm))
            scored.append((entry, sim))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]
