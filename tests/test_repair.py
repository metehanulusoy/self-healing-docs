from __future__ import annotations

import httpx
import pytest

from healdocs.models import (
    ChangedSymbol,
    CodeKind,
    CodeSymbol,
    DocSection,
    StalenessReport,
    Verdict,
)
from healdocs.repair import propose_repair_async, verdict_from_confidence, verify_staleness_async
from healdocs.repair.verifier import _parse

from .conftest import chat_json


def _change(name: str = "checkout", change_type: str = "modified") -> ChangedSymbol:
    sym = CodeSymbol(
        qualified_name=name,
        kind=CodeKind.FUNCTION,
        file="src/x.py",
        start_line=1,
        end_line=5,
        signature=f"def {name}(cart, *, async_mode=True):",
        body_excerpt="...",
    )
    return ChangedSymbol(symbol=sym, change_type=change_type, old_signature=f"def {name}(cart):")


def _section() -> DocSection:
    return DocSection(
        file="docs/checkout.md",
        heading="Checkout",
        heading_level=2,
        start_line=10,
        end_line=20,
        body="The checkout function takes a cart and processes it synchronously.",
    )


def test_verdict_from_confidence_thresholds() -> None:
    assert verdict_from_confidence(0.9, auto_fix_threshold=0.85, flag_threshold=0.55) is Verdict.AUTO_FIX
    assert verdict_from_confidence(0.7, auto_fix_threshold=0.85, flag_threshold=0.55) is Verdict.FLAG_FOR_REVIEW
    assert verdict_from_confidence(0.4, auto_fix_threshold=0.85, flag_threshold=0.55) is Verdict.SKIP


def test_parse_invalid_returns_not_stale() -> None:
    rep = _parse("not json", change=_change(), section=_section())
    assert rep.is_stale is False
    assert "parse error" in rep.rationale


@pytest.mark.asyncio
async def test_verify_staleness_parses_response(llm_client_factory) -> None:
    payload = {
        "is_stale": True,
        "confidence": 0.9,
        "rationale": "doc says synchronous, code now async",
        "suggested_patch": "The checkout function takes a cart and processes it asynchronously.",
    }
    client = llm_client_factory(lambda r: chat_json(payload))
    try:
        report = await verify_staleness_async(
            client=client, repair_model="gpt-4o", change=_change(), section=_section(),
        )
    finally:
        await client.aclose()
    assert report.is_stale is True
    assert report.confidence == pytest.approx(0.9)
    assert report.suggested_patch is not None


@pytest.mark.asyncio
async def test_propose_repair_uses_suggested_patch_for_auto_fix(llm_client_factory) -> None:
    report = StalenessReport(
        symbol_qualified_name="checkout",
        doc_section_id=_section().section_id,
        is_stale=True,
        confidence=0.95,
        rationale="...",
        suggested_patch="async-aware copy",
    )
    style_seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read().decode()
        if "audit a documentation patch" in body:
            style_seen.append(body)
            return chat_json({"approve": True, "rewrite": None, "reason": "ok"})
        # If the drafter is hit, the test failed.
        return chat_json({"new_body": "should-not-be-used", "rationale": "x"})

    client = llm_client_factory(handler)
    try:
        proposal = await propose_repair_async(
            client=client,
            repair_model="gpt-4o",
            style_check_model="gpt-4o-mini",
            change=_change(),
            section=_section(),
            report=report,
            auto_fix_threshold=0.85,
            flag_threshold=0.55,
        )
    finally:
        await client.aclose()

    assert proposal is not None
    assert proposal.verdict is Verdict.AUTO_FIX
    assert proposal.new_text == "async-aware copy"
    assert style_seen, "style preservation pass should have run"


@pytest.mark.asyncio
async def test_propose_repair_skips_when_low_confidence(llm_client_factory) -> None:
    report = StalenessReport(
        symbol_qualified_name="checkout",
        doc_section_id=_section().section_id,
        is_stale=True,
        confidence=0.3,
        rationale="weak",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("LLM should NOT be called for SKIP verdicts")

    client = llm_client_factory(handler)
    try:
        proposal = await propose_repair_async(
            client=client,
            repair_model="gpt-4o",
            style_check_model="gpt-4o-mini",
            change=_change(),
            section=_section(),
            report=report,
            auto_fix_threshold=0.85,
            flag_threshold=0.55,
        )
    finally:
        await client.aclose()

    assert proposal is None


@pytest.mark.asyncio
async def test_propose_repair_drafts_when_no_suggested_patch(llm_client_factory) -> None:
    report = StalenessReport(
        symbol_qualified_name="checkout",
        doc_section_id=_section().section_id,
        is_stale=True,
        confidence=0.7,
        rationale="needs rewrite",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.read().decode()
        if "rewrite a single section" in body:
            return chat_json({"new_body": "DRAFTED COPY", "rationale": "ok"})
        return chat_json({"approve": True, "reason": "ok"})

    client = llm_client_factory(handler)
    try:
        proposal = await propose_repair_async(
            client=client,
            repair_model="gpt-4o",
            style_check_model="gpt-4o-mini",
            change=_change(),
            section=_section(),
            report=report,
            auto_fix_threshold=0.85,
            flag_threshold=0.55,
        )
    finally:
        await client.aclose()

    assert proposal is not None
    assert proposal.verdict is Verdict.FLAG_FOR_REVIEW
    assert proposal.new_text == "DRAFTED COPY"
