from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from healdocs.llm_client import LLMClient


def _embedding(seed: int, dim: int = 32) -> list[float]:
    """Deterministic pseudo-embedding so tests are reproducible without numpy seeding."""
    import math

    return [math.sin(seed * (i + 1) / 7) for i in range(dim)]


@pytest.fixture
def llm_client_factory() -> Callable[[Callable[[httpx.Request], httpx.Response]], LLMClient]:
    def make(handler: Callable[[httpx.Request], httpx.Response]) -> LLMClient:
        transport = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return LLMClient(api_key="test", client=transport, max_retries=0)

    return make


def chat_json(content: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(content)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5},
        },
    )


def chat_text(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5},
        },
    )


def embed_response(seeds: list[int], dim: int = 32) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "data": [{"embedding": _embedding(seed, dim)} for seed in seeds],
        },
    )


def write_file(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path
