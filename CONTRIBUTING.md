# Contributing

## Local setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
make check
```

`make check` runs `ruff` + `mypy --strict` + `pytest --cov`. PRs are blocked until coverage stays at or above **80 %**.

## Conventions

- **Conventional commits.** `feat(repair): ...`, `fix(parser): ...`, `docs(adr): ...`.
- **No untyped public API.** `mypy --strict` will reject it.
- **No real network in tests.** Use `httpx.MockTransport` (see `tests/conftest.py`).
- **Action surface is stable.** Renaming an `action.yml` input is a breaking change; bump the major version.
- **Threshold defaults are part of the public API.** Changing `auto-fix-threshold` or `flag-threshold` defaults requires a CHANGELOG entry.

## Code of conduct

Be kind. Disagreements are about the work, never about people.
