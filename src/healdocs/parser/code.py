"""AST-based Python symbol extractor.

Why AST instead of regex: regex over Python source breaks on multi-line
signatures, decorators, and inner classes. AST handles all three for free,
gives us start/end line numbers from `lineno` and `end_lineno`, and is in the
stdlib (no extra dep, no Tree-sitter setup).

Each function and class becomes one `CodeSymbol`. Module-level docstrings
become a `MODULE` symbol so README-style documentation can link to them too.

Routes are detected via decorator-name heuristics (`@app.get(...)`, `@router.post(...)`,
`@app.route(...)`) — sufficient for FastAPI/Flask/Django use cases without
parsing the framework's runtime.
"""

from __future__ import annotations

import ast
from pathlib import Path

from ..models import CodeKind, CodeSymbol, normalize_path

_ROUTE_DECORATOR_HINTS = (
    "get",
    "post",
    "put",
    "patch",
    "delete",
    "route",
)
_MAX_BODY_EXCERPT_CHARS = 800


def parse_python_file(path: Path) -> list[CodeSymbol]:
    if not path.exists():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8")
    return parse_python_source(text, normalize_path(path))


def parse_python_source(source: str, file: str) -> list[CodeSymbol]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    symbols: list[CodeSymbol] = []
    lines = source.splitlines()

    module_doc = ast.get_docstring(tree)
    if module_doc:
        symbols.append(
            CodeSymbol(
                qualified_name=_module_name_from_file(file),
                kind=CodeKind.MODULE,
                file=file,
                start_line=1,
                end_line=min(20, len(lines) or 1),
                signature=f"# module {_module_name_from_file(file)}",
                body_excerpt=module_doc[:_MAX_BODY_EXCERPT_CHARS],
            )
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            symbols.append(_symbol_for_function(node, file, lines))
        elif isinstance(node, ast.ClassDef):
            symbols.append(_symbol_for_class(node, file, lines))
    return symbols


def _module_name_from_file(file: str) -> str:
    parts = file.replace("\\", "/").split("/")
    if parts and parts[-1].endswith(".py"):
        parts[-1] = parts[-1][:-3]
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _symbol_for_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef, file: str, lines: list[str]
) -> CodeSymbol:
    start = node.lineno
    end = node.end_lineno or start
    signature_line = (lines[start - 1] if start - 1 < len(lines) else "").strip()
    decorators = [_decorator_name(d) for d in node.decorator_list]
    is_route = any(_looks_like_route(d) for d in decorators)
    kind = CodeKind.ROUTE if is_route else CodeKind.FUNCTION
    body_excerpt = _excerpt(lines, start, end, max_chars=_MAX_BODY_EXCERPT_CHARS)
    qualified = node.name
    return CodeSymbol(
        qualified_name=qualified,
        kind=kind,
        file=file,
        start_line=start,
        end_line=end,
        signature=signature_line,
        body_excerpt=body_excerpt,
    )


def _symbol_for_class(node: ast.ClassDef, file: str, lines: list[str]) -> CodeSymbol:
    start = node.lineno
    end = node.end_lineno or start
    signature_line = (lines[start - 1] if start - 1 < len(lines) else "").strip()
    body_excerpt = _excerpt(lines, start, end, max_chars=_MAX_BODY_EXCERPT_CHARS)
    return CodeSymbol(
        qualified_name=node.name,
        kind=CodeKind.CLASS,
        file=file,
        start_line=start,
        end_line=end,
        signature=signature_line,
        body_excerpt=body_excerpt,
    )


def _decorator_name(d: ast.expr) -> str:
    if isinstance(d, ast.Name):
        return d.id
    if isinstance(d, ast.Attribute):
        parts: list[str] = []
        cur: ast.expr | None = d
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        return ".".join(reversed(parts))
    if isinstance(d, ast.Call):
        return _decorator_name(d.func)
    return ""


def _looks_like_route(decorator_name: str) -> bool:
    if not decorator_name:
        return False
    last = decorator_name.split(".")[-1].lower()
    return last in _ROUTE_DECORATOR_HINTS


def _excerpt(lines: list[str], start: int, end: int, *, max_chars: int) -> str:
    snippet = "\n".join(lines[start - 1 : end])
    if len(snippet) > max_chars:
        return snippet[: max_chars - 1] + "…"
    return snippet
