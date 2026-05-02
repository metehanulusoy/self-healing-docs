"""Embed symbols and doc sections; query for nearest sections per changed symbol."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from ..llm_client import LLMClient
from ..logging import get_logger
from ..models import CodeSymbol, DocSection, Link
from ..parser import parse_markdown_file, parse_python_file
from ..store import EmbeddingIndex
from ..store.index import content_hash

log = get_logger(__name__)


async def build_or_update_index(
    *,
    client: LLMClient,
    embedding_model: str,
    code_files: Iterable[Path],
    docs_files: Iterable[Path],
    index: EmbeddingIndex,
    batch_size: int = 64,
) -> None:
    """Walk code and docs, embed only the rows whose content hash changed.

    Incremental update: each entry stores the SHA-256 of the embedded text under
    `extra["hash"]`. We re-embed only when the text changes, which keeps the
    Action's per-PR runtime under the spec's < 30s overhead target on warm cache.
    """
    new_symbols: list[tuple[str, str]] = []  # (key, text)
    for file in code_files:
        for sym in parse_python_file(file):
            text = sym.text_for_embedding()
            h = content_hash(text)
            existing = index.get(kind="symbol", key=sym.qualified_name)
            if existing is not None and existing.extra.get("hash") == h:
                continue
            new_symbols.append((sym.qualified_name, text))
            index.upsert(
                kind="symbol",
                key=sym.qualified_name,
                embedding=[],  # placeholder; filled in below
                extra={
                    "hash": h,
                    "file": sym.file,
                    "kind": sym.kind.value,
                    "signature": sym.signature[:300],
                },
            )

    new_sections: list[tuple[str, str]] = []
    for file in docs_files:
        for sec in parse_markdown_file(file):
            text = sec.text_for_embedding()
            h = content_hash(text)
            existing = index.get(kind="section", key=sec.section_id)
            if existing is not None and existing.extra.get("hash") == h:
                continue
            new_sections.append((sec.section_id, text))
            index.upsert(
                kind="section",
                key=sec.section_id,
                embedding=[],
                extra={
                    "hash": h,
                    "file": sec.file,
                    "heading": sec.heading[:200],
                    "start_line": str(sec.start_line),
                    "end_line": str(sec.end_line),
                },
            )

    await _fill_embeddings(client, embedding_model, "symbol", new_symbols, index, batch_size)
    await _fill_embeddings(client, embedding_model, "section", new_sections, index, batch_size)
    index.save()
    log.info(
        "linker.index.updated",
        symbols=len(new_symbols),
        sections=len(new_sections),
        total=len(index),
    )


async def _fill_embeddings(
    client: LLMClient,
    embedding_model: str,
    kind: str,
    pairs: list[tuple[str, str]],
    index: EmbeddingIndex,
    batch_size: int,
) -> None:
    for i in range(0, len(pairs), batch_size):
        batch = pairs[i : i + batch_size]
        keys = [k for k, _ in batch]
        texts = [t for _, t in batch]
        embeddings = await client.embed_batch(embedding_model, texts)
        for key, emb in zip(keys, embeddings, strict=True):
            entry = index.get(kind=kind, key=key)
            if entry is None:
                continue
            index.upsert(
                kind=kind,
                key=key,
                embedding=list(emb),
                extra=entry.extra,
            )


async def find_related_sections(
    *,
    client: LLMClient,
    embedding_model: str,
    symbols: list[CodeSymbol],
    sections: list[DocSection],
    top_k: int = 3,
    min_similarity: float = 0.55,
) -> list[Link]:
    """Compute one-shot top-K links between two in-memory lists.

    Used for tests and dry runs; production work goes through `EmbeddingIndex`.
    """
    if not symbols or not sections:
        return []

    sym_texts = [s.text_for_embedding() for s in symbols]
    sec_texts = [s.text_for_embedding() for s in sections]
    sym_emb = await client.embed_batch(embedding_model, sym_texts)
    sec_emb = await client.embed_batch(embedding_model, sec_texts)

    import numpy as np

    sym_arr = np.asarray(sym_emb, dtype=np.float64)
    sec_arr = np.asarray(sec_emb, dtype=np.float64)
    sym_arr /= np.maximum(np.linalg.norm(sym_arr, axis=1, keepdims=True), 1e-9)
    sec_arr /= np.maximum(np.linalg.norm(sec_arr, axis=1, keepdims=True), 1e-9)
    sims = sym_arr @ sec_arr.T  # (S, D)

    links: list[Link] = []
    for si, sym in enumerate(symbols):
        order = np.argsort(-sims[si])[:top_k]
        for di in order:
            score = float(sims[si][di])
            if score < min_similarity:
                continue
            links.append(
                Link(
                    symbol_qualified_name=sym.qualified_name,
                    doc_section_id=sections[di].section_id,
                    similarity=score,
                )
            )
    return links
