"""LLM staleness verifier.

Takes a (changed_symbol, candidate_section) pair, asks an LLM to decide whether
the section is now stale because of the symbol's change, and returns a typed
`StalenessReport`. The prompt is JSON-only so callers never have to parse
free-form text.
"""

from __future__ import annotations

import json
import re
from typing import Final

from ..llm_client import ChatMessage, LLMClient
from ..models import ChangedSymbol, DocSection, StalenessReport

_JSON_OBJ: Final[re.Pattern[str]] = re.compile(r"\{.*\}", re.DOTALL)

_VERIFIER_SYSTEM = (
    "You audit a single section of technical documentation against a code change. "
    "Decide whether the section is now STALE — i.e. it claims something the new "
    "code no longer does, references a renamed/removed symbol, or describes "
    "behavior that visibly diverges from the code. Be conservative: a section "
    "that simply doesn't mention the change is NOT stale. "
    "Return JSON: {\"is_stale\": <bool>, \"confidence\": <0-1>, "
    "\"rationale\": \"<short>\", \"suggested_patch\": \"<replacement markdown OR null>\"}. "
    "Output ONLY JSON."
)

_VERIFIER_USER = (
    "CODE CHANGE\n"
    "  qualified_name: {name}\n"
    "  change_type: {change_type}\n"
    "  old_signature: {old_sig}\n"
    "  new_signature: {new_sig}\n"
    "  body excerpt:\n{body}\n\n"
    "DOC SECTION ({file} lines {start}-{end}, heading: {heading})\n"
    "{doc_text}\n\n"
    "Return JSON now."
)


async def verify_staleness_async(
    *,
    client: LLMClient,
    repair_model: str,
    change: ChangedSymbol,
    section: DocSection,
) -> StalenessReport:
    payload = _VERIFIER_USER.format(
        name=change.symbol.qualified_name,
        change_type=change.change_type,
        old_sig=change.old_signature or "(not previously present)",
        new_sig=change.symbol.signature,
        body=change.symbol.body_excerpt[:1500],
        file=section.file,
        start=section.start_line,
        end=section.end_line,
        heading=section.heading or "(no heading)",
        doc_text=section.body[:3000],
    )

    response = await client.chat(
        model=repair_model,
        messages=[
            ChatMessage(role="system", content=_VERIFIER_SYSTEM),
            ChatMessage(role="user", content=payload),
        ],
        temperature=0.0,
        max_tokens=600,
        response_format={"type": "json_object"},
    )
    return _parse(response.content, change=change, section=section)


def _parse(raw: str, *, change: ChangedSymbol, section: DocSection) -> StalenessReport:
    match = _JSON_OBJ.search(raw)
    if match is None:
        return StalenessReport(
            symbol_qualified_name=change.symbol.qualified_name,
            doc_section_id=section.section_id,
            is_stale=False,
            confidence=0.0,
            rationale=f"verifier: parse error: {raw[:120]}",
        )
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        return StalenessReport(
            symbol_qualified_name=change.symbol.qualified_name,
            doc_section_id=section.section_id,
            is_stale=False,
            confidence=0.0,
            rationale=f"verifier: parse error: {exc}",
        )
    is_stale = bool(data.get("is_stale", False))
    try:
        confidence = float(data.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    rationale = str(data.get("rationale", "")).strip() or "no rationale"
    suggested_raw = data.get("suggested_patch")
    suggested = (
        str(suggested_raw).strip()
        if isinstance(suggested_raw, str) and suggested_raw.strip()
        else None
    )
    return StalenessReport(
        symbol_qualified_name=change.symbol.qualified_name,
        doc_section_id=section.section_id,
        is_stale=is_stale,
        confidence=confidence,
        rationale=rationale,
        suggested_patch=suggested,
    )
