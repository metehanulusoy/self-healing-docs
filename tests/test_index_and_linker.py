from __future__ import annotations

from pathlib import Path

import pytest

from healdocs.linker import build_or_update_index, find_related_sections
from healdocs.models import CodeKind, CodeSymbol, DocSection
from healdocs.store import EmbeddingIndex
from healdocs.store.index import content_hash

from .conftest import embed_response, write_file


def test_index_upsert_search_and_persist(tmp_path: Path) -> None:
    idx_path = tmp_path / "i.json"
    idx = EmbeddingIndex(idx_path)
    idx.upsert(kind="symbol", key="add", embedding=[1.0, 0.0, 0.0])
    idx.upsert(kind="symbol", key="sub", embedding=[0.0, 1.0, 0.0])
    idx.upsert(kind="section", key="docs.md#L1-L4", embedding=[0.99, 0.0, 0.1])
    idx.save()

    reopened = EmbeddingIndex(idx_path)
    assert len(reopened) == 3
    top = reopened.search([1.0, 0.0, 0.0], kind="symbol", top_k=1)
    assert top and top[0][0].key == "add"


def test_index_delete_and_get(tmp_path: Path) -> None:
    idx = EmbeddingIndex(tmp_path / "i.json")
    idx.upsert(kind="symbol", key="x", embedding=[0.0, 1.0])
    assert idx.get(kind="symbol", key="x") is not None
    assert idx.delete(kind="symbol", key="x") is True
    assert idx.delete(kind="symbol", key="x") is False
    assert idx.get(kind="symbol", key="x") is None


def test_content_hash_is_stable() -> None:
    assert content_hash("abc") == content_hash("abc")
    assert content_hash("abc") != content_hash("abd")


@pytest.mark.asyncio
async def test_find_related_sections_links_top_match(
    llm_client_factory,
) -> None:
    sym = CodeSymbol(
        qualified_name="checkout",
        kind=CodeKind.FUNCTION,
        file="src/cart.py",
        start_line=1,
        end_line=10,
        signature="def checkout(cart):",
    )
    sec_match = DocSection(
        file="docs/checkout.md",
        heading="Checkout flow",
        heading_level=1,
        start_line=1,
        end_line=20,
        body="describes the checkout function",
    )
    sec_unrelated = DocSection(
        file="docs/admin.md",
        heading="Admin",
        heading_level=1,
        start_line=1,
        end_line=5,
        body="unrelated admin notes",
    )

    seeds = iter([1, 1, 2])  # symbol embedding aligned with checkout doc

    def handler(request):
        path = request.url.path
        if path.endswith("/embeddings"):
            body = request.read()
            # Two embed calls: one for symbols (1 vec), one for sections (2 vecs).
            return embed_response([next(seeds) for _ in range(_count_inputs(body))])
        raise AssertionError(f"unexpected path {path}")

    client = llm_client_factory(handler)
    try:
        links = await find_related_sections(
            client=client,
            embedding_model="text-embedding-3-small",
            symbols=[sym],
            sections=[sec_match, sec_unrelated],
            top_k=1,
            min_similarity=0.0,
        )
    finally:
        await client.aclose()
    assert links and links[0].symbol_qualified_name == "checkout"


@pytest.mark.asyncio
async def test_build_or_update_index_skips_unchanged(
    tmp_path: Path, llm_client_factory
) -> None:
    code = write_file(
        tmp_path / "src" / "x.py",
        "def hello():\n    return 'hi'\n",
    )
    docs = write_file(
        tmp_path / "docs" / "guide.md",
        "# Hello\nUse hello() to greet.\n",
    )
    embedded_calls = {"n": 0}

    def handler(request):
        if request.url.path.endswith("/embeddings"):
            embedded_calls["n"] += 1
            body = request.read()
            return embed_response([1] * _count_inputs(body))
        raise AssertionError(f"unexpected path {request.url.path}")

    client = llm_client_factory(handler)
    idx = EmbeddingIndex(tmp_path / "i.json")
    try:
        await build_or_update_index(
            client=client,
            embedding_model="text-embedding-3-small",
            code_files=[code],
            docs_files=[docs],
            index=idx,
        )
        first = embedded_calls["n"]
        # Same content → second pass should NOT call the embeddings API.
        await build_or_update_index(
            client=client,
            embedding_model="text-embedding-3-small",
            code_files=[code],
            docs_files=[docs],
            index=idx,
        )
        assert embedded_calls["n"] == first
    finally:
        await client.aclose()


def _count_inputs(body: bytes) -> int:
    import json

    parsed = json.loads(body)
    inputs = parsed.get("input", [])
    if isinstance(inputs, list):
        return len(inputs)
    return 1
