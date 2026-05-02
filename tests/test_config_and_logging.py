from __future__ import annotations

import pytest

from healdocs.config import load_settings
from healdocs.logging import configure, get_logger


def test_default_settings() -> None:
    s = load_settings()
    assert s.embedding_model == "text-embedding-3-small"
    assert s.auto_fix_threshold >= s.flag_threshold


def test_thresholds_must_be_consistent() -> None:
    with pytest.raises(ValueError, match="auto_fix_threshold"):
        load_settings(auto_fix_threshold=0.4, flag_threshold=0.6)


def test_logging_configure_idempotent() -> None:
    configure("INFO")
    configure("DEBUG")
    log = get_logger("t")
    log.info("ok")


def test_llm_client_raises_on_400(llm_client_factory) -> None:  # type: ignore[no-untyped-def]
    import asyncio

    import httpx

    from healdocs.llm_client import ChatMessage, LLMError

    client = llm_client_factory(lambda r: httpx.Response(400, text="bad"))
    try:
        with pytest.raises(LLMError) as ei:
            asyncio.run(client.chat(model="gpt-4o-mini", messages=[ChatMessage(role="user", content="x")]))
        assert ei.value.status == 400
    finally:
        asyncio.run(client.aclose())
