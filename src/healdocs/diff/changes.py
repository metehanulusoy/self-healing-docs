"""Git-diff → ChangedSymbol resolver.

Two layers:

1. `parse_unified_diff` — wraps `unidiff` to give us a typed list of file-level
   patches, with per-hunk added/removed line numbers in the post-image.
2. `changed_symbols_between_sources` — given the *before* and *after* source
   text of one file, parse symbols on both sides and emit `ChangedSymbol`
   records (added / removed / modified). This avoids heuristic matching
   against diff hunks and is robust to renames within a file.

`is_meaningful_change` filters whitespace-only and comment-only edits before
we spend a single embedding on them.
"""

from __future__ import annotations

import ast
import re

from unidiff import PatchSet

from ..models import ChangedSymbol, CodeKind, CodeSymbol
from ..parser.code import parse_python_source

_COMMENT_OR_BLANK = re.compile(r"^\s*(#.*)?$")


def parse_unified_diff(diff_text: str) -> PatchSet:
    return PatchSet(diff_text)


def is_meaningful_change(diff_text: str) -> bool:
    """True iff the diff contains at least one non-comment, non-whitespace edit."""
    patches = parse_unified_diff(diff_text)
    for patch in patches:
        for hunk in patch:
            for line in hunk:
                if not (line.is_added or line.is_removed):
                    continue
                payload = line.value.rstrip("\n")
                if _COMMENT_OR_BLANK.match(payload):
                    continue
                return True
    return False


def changed_symbols_between_sources(
    *,
    file: str,
    before: str | None,
    after: str | None,
) -> list[ChangedSymbol]:
    """Compare symbol sets across two versions of one file.

    `before=None` means the file is newly added (every symbol is "added").
    `after=None` means the file was deleted (every symbol is "removed").
    """
    before_syms: list[CodeSymbol] = (
        parse_python_source(before, file) if before is not None else []
    )
    after_syms: list[CodeSymbol] = (
        parse_python_source(after, file) if after is not None else []
    )

    before_by_name: dict[str, CodeSymbol] = {s.qualified_name: s for s in before_syms}
    after_by_name: dict[str, CodeSymbol] = {s.qualified_name: s for s in after_syms}

    changed: list[ChangedSymbol] = []
    for name, sym in after_by_name.items():
        prev = before_by_name.get(name)
        if prev is None:
            changed.append(ChangedSymbol(symbol=sym, change_type="added"))
            continue
        if _signature_changed(prev, sym) or _body_changed(prev, sym):
            changed.append(
                ChangedSymbol(
                    symbol=sym,
                    change_type="modified",
                    old_signature=prev.signature,
                )
            )
    for name, prev in before_by_name.items():
        if name not in after_by_name:
            changed.append(
                ChangedSymbol(
                    symbol=prev,
                    change_type="removed",
                    old_signature=prev.signature,
                )
            )
    return changed


def _signature_changed(a: CodeSymbol, b: CodeSymbol) -> bool:
    return _normalize_sig(a.signature) != _normalize_sig(b.signature)


def _normalize_sig(sig: str) -> str:
    return re.sub(r"\s+", " ", sig.strip())


def _body_changed(a: CodeSymbol, b: CodeSymbol) -> bool:
    # We compare the body excerpt. For meaningful documentation impact, this is
    # the right granularity; whitespace was already filtered upstream.
    return _normalize_sig(a.body_excerpt) != _normalize_sig(b.body_excerpt)


def kinds_of_interest(changed: list[ChangedSymbol]) -> list[ChangedSymbol]:
    """Drop changes that are unlikely to need doc updates (e.g. tiny test-only modules)."""
    return [
        c for c in changed
        if c.symbol.kind in {CodeKind.FUNCTION, CodeKind.CLASS, CodeKind.ROUTE, CodeKind.MODULE}
    ]


def safe_parse(text: str) -> bool:
    """Whether the text parses as Python — used to short-circuit on broken patches."""
    try:
        ast.parse(text)
    except SyntaxError:
        return False
    return True
