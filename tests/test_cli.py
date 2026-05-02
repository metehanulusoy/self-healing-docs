"""CLI dry-run path. Stubs out network and GitHub."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from click.testing import CliRunner

from healdocs.cli import main as cli_main


def _embed_response(n: int) -> httpx.Response:
    return httpx.Response(
        200,
        json={"data": [{"embedding": [1.0, 0.0, 0.0]} for _ in range(n)]},
    )


def _chat_response(payload: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(payload)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5},
        },
    )


@pytest.fixture
def fake_openai(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    counts = {"embed": 0, "chat": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/embeddings"):
            counts["embed"] += 1
            body = json.loads(request.content)
            n = len(body.get("input", []))
            return _embed_response(n)
        if request.url.path.endswith("/chat/completions"):
            counts["chat"] += 1
            body = request.content.decode()
            if "audit a single section" in body:
                return _chat_response(
                    {
                        "is_stale": True,
                        "confidence": 0.9,
                        "rationale": "out of date",
                        "suggested_patch": "REWRITTEN",
                    }
                )
            if "audit a documentation patch" in body:
                return _chat_response({"approve": True, "rewrite": None, "reason": "ok"})
            return _chat_response(
                {"new_body": "REWRITTEN", "rationale": "ok"}
            )
        raise AssertionError(f"unexpected path {request.url.path}")

    transport = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    real_init = __import__("healdocs.llm_client", fromlist=["LLMClient"]).LLMClient.__init__

    def patched_init(self, api_key, base_url="https://api.openai.com/v1", timeout_s=60.0,
                     max_retries=2, client=None):  # type: ignore[no-untyped-def]
        real_init(self, api_key=api_key, base_url=base_url, timeout_s=timeout_s,
                  max_retries=0, client=transport)

    monkeypatch.setattr(
        "healdocs.llm_client.LLMClient.__init__",
        patched_init,
    )
    return counts


def test_cli_check_dry_run(fake_openai: dict[str, int], tmp_path: Path,
                           monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "docs").mkdir(parents=True)
    before = tmp_path / "before"
    (before / "src").mkdir(parents=True)

    (repo / "src" / "x.py").write_text(
        "def checkout(cart, *, async_mode=True):\n    return cart\n",
        encoding="utf-8",
    )
    (before / "src" / "x.py").write_text(
        "def checkout(cart):\n    return cart\n",
        encoding="utf-8",
    )
    (repo / "docs" / "guide.md").write_text(
        "# Checkout\nThe checkout function takes a cart and returns it.\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("HEALDOCS_OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("HEALDOCS_REPO_ROOT", str(repo))
    monkeypatch.setenv("HEALDOCS_INDEX_PATH", str(tmp_path / "i.json"))
    monkeypatch.setenv("HEALDOCS_DOCS_GLOBS", "docs/**/*.md")
    monkeypatch.setenv("HEALDOCS_CODE_GLOBS", "src/**/*.py")

    runner = CliRunner()
    result = runner.invoke(
        cli_main,
        [
            "check",
            "--before-dir",
            str(before),
            "--after-dir",
            str(repo),
            "--changed-files",
            "src/x.py",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "auto_fix=" in result.output
