"""Markdown section splitter.

Heading-aware: each `# ... ## ... ###` block becomes one `DocSection`. The
parser preserves the heading text and level so style preservation downstream
can keep heading capitalization, punctuation, and depth consistent.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..models import DocSection, normalize_path

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^```")


def parse_markdown_file(path: Path) -> list[DocSection]:
    if not path.exists():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8")
    return parse_markdown_source(text, normalize_path(path))


def parse_markdown_source(source: str, file: str) -> list[DocSection]:
    lines = source.splitlines()
    if not lines:
        return []

    sections: list[DocSection] = []
    current_heading = ""
    current_level = 1
    body_lines: list[str] = []
    section_start = 1
    in_fence = False
    has_emitted_heading = False

    for idx, line in enumerate(lines, start=1):
        if _FENCE_RE.match(line):
            in_fence = not in_fence

        match = _HEADING_RE.match(line) if not in_fence else None
        if match is not None:
            if has_emitted_heading or body_lines:
                sections.append(
                    DocSection(
                        file=file,
                        heading=current_heading,
                        heading_level=current_level,
                        start_line=section_start,
                        end_line=max(section_start, idx - 1),
                        body="\n".join(body_lines).strip(),
                    )
                )
            current_level = len(match.group(1))
            current_heading = match.group(2).strip()
            section_start = idx
            body_lines = []
            has_emitted_heading = True
            continue

        body_lines.append(line)

    sections.append(
        DocSection(
            file=file,
            heading=current_heading,
            heading_level=current_level,
            start_line=section_start,
            end_line=len(lines),
            body="\n".join(body_lines).strip(),
        )
    )

    # Drop completely-empty sections that have neither heading nor body.
    return [s for s in sections if s.heading or s.body]
