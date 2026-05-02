"""Repair engine: turn a stale verdict into a concrete file edit.

Two passes:

1. **Drafter** uses the verifier's `suggested_patch` if present, otherwise
   asks the same model for a targeted replacement of the exact section body.
2. **Style-preservation pass** runs a smaller model that compares the original
   section to the candidate replacement and rejects (or rewrites) edits that
   change voice, list style, heading depth, or fenced-code conventions.

The result is a `RepairProposal` with a `Verdict` derived from the verifier's
confidence: above `auto_fix_threshold` the proposal becomes a PR commit;
between `flag_threshold` and `auto_fix_threshold` it becomes a PR comment for
human review; below that we skip it entirely.
"""

from __future__ import annotations

import json
import re
from typing import Final

from ..llm_client import ChatMessage, LLMClient
from ..models import (
    ChangedSymbol,
    DocSection,
    RepairProposal,
    StalenessReport,
    Verdict,
)

_JSON_OBJ: Final[re.Pattern[str]] = re.compile(r"\{.*\}", re.DOTALL)

_DRAFTER_SYSTEM = (
    "You rewrite a single section of technical documentation to reflect a code "
    "change. Preserve the section's heading, list/paragraph style, and tone. "
    "Do not introduce new sections or links. Return JSON: "
    "{\"new_body\": \"<replacement markdown for the BODY ONLY, no heading>\", "
    "\"rationale\": \"<short>\"}. Output ONLY JSON."
)

_STYLE_SYSTEM = (
    "You audit a documentation patch for style preservation. Given ORIGINAL and "
    "CANDIDATE markdown bodies, return JSON: {\"approve\": <bool>, "
    "\"rewrite\": \"<rewritten body or null>\", \"reason\": \"<short>\"}. "
    "Approve if the candidate keeps the original's voice, list style, and code-fence "
    "conventions. Otherwise, set approve=false and provide a rewrite that fixes "
    "those issues while preserving the candidate's factual content. Output ONLY JSON."
)


def verdict_from_confidence(
    confidence: float, *, auto_fix_threshold: float, flag_threshold: float
) -> Verdict:
    if confidence >= auto_fix_threshold:
        return Verdict.AUTO_FIX
    if confidence >= flag_threshold:
        return Verdict.FLAG_FOR_REVIEW
    return Verdict.SKIP


async def propose_repair_async(
    *,
    client: LLMClient,
    repair_model: str,
    style_check_model: str,
    change: ChangedSymbol,
    section: DocSection,
    report: StalenessReport,
    auto_fix_threshold: float,
    flag_threshold: float,
) -> RepairProposal | None:
    """Produce a RepairProposal for a stale section. Returns None if SKIP."""
    verdict = verdict_from_confidence(
        report.confidence,
        auto_fix_threshold=auto_fix_threshold,
        flag_threshold=flag_threshold,
    )
    if verdict is Verdict.SKIP:
        return None

    candidate_body = report.suggested_patch
    if candidate_body is None:
        candidate_body = await _draft_replacement(
            client=client,
            repair_model=repair_model,
            change=change,
            section=section,
            report=report,
        )
    if candidate_body is None:
        return None

    if verdict is Verdict.AUTO_FIX:
        candidate_body = await _style_preserve(
            client=client,
            style_model=style_check_model,
            original_body=section.body,
            candidate_body=candidate_body,
        )

    return RepairProposal(
        file=section.file,
        old_text=section.body,
        new_text=candidate_body,
        rationale=report.rationale,
        confidence=report.confidence,
        verdict=verdict,
    )


async def _draft_replacement(
    *,
    client: LLMClient,
    repair_model: str,
    change: ChangedSymbol,
    section: DocSection,
    report: StalenessReport,
) -> str | None:
    user = (
        f"CODE CHANGE\n"
        f"  qualified_name: {change.symbol.qualified_name}\n"
        f"  change_type: {change.change_type}\n"
        f"  old_signature: {change.old_signature or '(not previously present)'}\n"
        f"  new_signature: {change.symbol.signature}\n"
        f"  body excerpt:\n{change.symbol.body_excerpt[:1500]}\n\n"
        f"DOC SECTION ({section.file} lines {section.start_line}-{section.end_line}, "
        f"heading: {section.heading or '(no heading)'})\n"
        f"{section.body[:3000]}\n\n"
        f"VERIFIER RATIONALE: {report.rationale}\n\n"
        f"Return JSON now."
    )
    response = await client.chat(
        model=repair_model,
        messages=[
            ChatMessage(role="system", content=_DRAFTER_SYSTEM),
            ChatMessage(role="user", content=user),
        ],
        temperature=0.1,
        max_tokens=800,
        response_format={"type": "json_object"},
    )
    match = _JSON_OBJ.search(response.content)
    if match is None:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    body = data.get("new_body")
    if not isinstance(body, str) or not body.strip():
        return None
    return body.strip()


async def _style_preserve(
    *,
    client: LLMClient,
    style_model: str,
    original_body: str,
    candidate_body: str,
) -> str:
    user = (
        f"ORIGINAL\n{original_body[:3000]}\n\n"
        f"CANDIDATE\n{candidate_body[:3000]}\n\n"
        f"Return JSON now."
    )
    response = await client.chat(
        model=style_model,
        messages=[
            ChatMessage(role="system", content=_STYLE_SYSTEM),
            ChatMessage(role="user", content=user),
        ],
        temperature=0.0,
        max_tokens=800,
        response_format={"type": "json_object"},
    )
    match = _JSON_OBJ.search(response.content)
    if match is None:
        return candidate_body
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return candidate_body
    if data.get("approve"):
        return candidate_body
    rewrite = data.get("rewrite")
    if isinstance(rewrite, str) and rewrite.strip():
        return rewrite.strip()
    return candidate_body
