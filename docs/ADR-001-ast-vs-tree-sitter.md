# ADR-001: Python `ast` instead of Tree-sitter for symbol extraction

**Status:** Accepted

## Context

We need to extract function/class/route definitions with start/end line numbers from source files. Two options:

1. Python stdlib `ast` (Python only).
2. Tree-sitter (works for ~30 languages out of the box; per-grammar dependencies).

## Decision

Use stdlib `ast` for v0. The action targets Python projects; multi-language support is documented as a future extension behind the same `parser/` interface.

## Consequences

**Why this is right for v0:**

- **Zero dependency surface.** `ast` is in the stdlib. Tree-sitter requires a per-grammar `.so` file built per platform, which makes the GitHub Action's Docker image heavier and slower to cold-start.
- **`end_lineno` is reliable.** We need the end line of every symbol to render side-by-side diffs and to drive the embedding text. CPython 3.8+ populates `end_lineno` for free; with Tree-sitter we'd compute it from byte offsets.
- **Decorators come for free.** Detecting routes via `@app.get(...)` / `@router.post(...)` is straightforward AST walk. Tree-sitter can also do it but requires writing per-language queries.
- **Failure mode is graceful.** A syntax error in a file returns `[]` symbols; the action just skips that file and keeps going. With Tree-sitter we'd have a partial-AST recovery story to maintain.

**Trade-offs:**

- TypeScript/JS/Go/Rust users get nothing. We mitigate by stating clearly in the README that v0 is Python-only and by structuring `parser/code.py` so adding a `parser/typescript.py` (Tree-sitter-backed) is additive.
- Routes are detected via decorator name heuristics, not via framework introspection. Frameworks that don't use decorators (e.g. CLI argparse-based) won't be tagged as routes — but they'll still show up as `function` symbols, which is enough for the link graph.

## Alternatives considered

- **Tree-sitter from day one.** Better long-term, but the ratio of "v0 effort to ship" against "users who wanted multi-language on day one" was lopsided.
- **Per-language regex.** Fast to write, brittle to maintain. We've all seen this fail on multi-line signatures and decorators.

## Revisit if

- Multi-language support becomes a real ask. The `parse_python_file` interface is small and additive; a new `parse_typescript_file` plugs into the same `CodeSymbol` shape.
- A non-Python user opens an issue with a real test corpus we can validate against.
