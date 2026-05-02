# Changelog

All notable changes to this project will be documented in this file.

## [0.1.0] — Initial release

### Added
- Python AST symbol extractor (`function`, `class`, `route` via decorator detection, `module` for top-level docstrings).
- Heading-aware markdown splitter that skips headings inside fenced code blocks.
- Flat-file JSON `EmbeddingIndex` with content-hash incremental updates and NumPy cosine search.
- `unidiff`-backed change detection with whitespace/comment short-circuit.
- AST-diff `changed_symbols_between_sources(before, after)` — robust to renames within a file.
- LLM staleness verifier (JSON-only response_format) and two-pass repair engine (drafter + style-preservation).
- Confidence-based routing (auto-fix / flag-for-review / skip) with two configurable thresholds.
- PyGithub-backed PR creation: branch upsert, file commits, single PR per originating PR number.
- Stable single-comment review summary for FLAG_FOR_REVIEW proposals.
- Click CLI: `healdocs index`, `healdocs check`.
- Docker-based GitHub Action (`action.yml` + `entrypoint.sh`) with full `inputs` surface.
- ~50-test pytest suite (`httpx.MockTransport` doubles), mypy strict, ruff lint, ≥80 % coverage gate, CI matrix py3.11 / py3.12.
- Three architecture decision records (AST vs Tree-sitter, flat-JSON vs ChromaDB, dual-threshold routing).
