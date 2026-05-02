from __future__ import annotations

from pathlib import Path

from healdocs.models import CodeKind
from healdocs.parser.code import parse_python_source
from healdocs.parser.docs import parse_markdown_source

from .conftest import write_file


def test_parse_python_extracts_function_and_class() -> None:
    source = (
        '"""Module docstring."""\n'
        "\n"
        "def add(a: int, b: int) -> int:\n"
        '    """add two numbers."""\n'
        "    return a + b\n"
        "\n"
        "class Greeter:\n"
        '    """Says hello."""\n'
        "    def greet(self, name: str) -> str:\n"
        "        return f'hi {name}'\n"
    )
    syms = parse_python_source(source, "src/foo.py")
    names = sorted(s.qualified_name for s in syms)
    assert "add" in names
    assert "Greeter" in names
    assert "greet" in names
    module = next(s for s in syms if s.kind is CodeKind.MODULE)
    assert "Module docstring" in module.body_excerpt


def test_parse_python_detects_route_decorator() -> None:
    source = (
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n\n"
        "@router.get('/health')\n"
        "def health() -> dict:\n"
        "    return {'ok': True}\n"
    )
    syms = parse_python_source(source, "src/api.py")
    health = next(s for s in syms if s.qualified_name == "health")
    assert health.kind is CodeKind.ROUTE


def test_parse_python_returns_empty_on_syntax_error() -> None:
    syms = parse_python_source("def broken(", "x.py")
    assert syms == []


def test_parse_markdown_splits_by_heading() -> None:
    src = (
        "# Title\n"
        "intro\n\n"
        "## Sub\n"
        "more text\n\n"
        "## Another\n"
        "tail\n"
    )
    sections = parse_markdown_source(src, "README.md")
    headings = [s.heading for s in sections]
    assert headings == ["Title", "Sub", "Another"]


def test_parse_markdown_ignores_headings_inside_fences() -> None:
    src = (
        "# Top\n\n"
        "```\n"
        "# not a heading\n"
        "```\n"
        "## Real\n"
        "body\n"
    )
    sections = parse_markdown_source(src, "README.md")
    assert [s.heading for s in sections] == ["Top", "Real"]


def test_parse_markdown_file_roundtrip(tmp_path: Path) -> None:
    p = write_file(tmp_path / "doc.md", "# H1\nbody\n## H2\nbody2\n")
    sections = list(__import__("healdocs.parser.docs", fromlist=["parse_markdown_file"])
                    .parse_markdown_file(p))
    assert [s.heading for s in sections] == ["H1", "H2"]
