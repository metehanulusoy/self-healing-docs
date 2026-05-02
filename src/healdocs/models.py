"""Pydantic v2 domain models."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class CodeKind(StrEnum):
    FUNCTION = "function"
    CLASS = "class"
    ROUTE = "route"
    MODULE = "module"


class CodeSymbol(BaseModel):
    """A code-side anchor: function, class, route handler, etc."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    qualified_name: str = Field(min_length=1)
    kind: CodeKind
    file: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    signature: str
    body_excerpt: str = ""

    def text_for_embedding(self) -> str:
        return f"[{self.kind.value}] {self.qualified_name}\n{self.signature}\n{self.body_excerpt}"


class DocSection(BaseModel):
    """A docs-side anchor: a markdown section under a heading."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    file: str
    heading: str = ""
    heading_level: int = Field(default=1, ge=1)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    body: str

    @property
    def section_id(self) -> str:
        return f"{self.file}#L{self.start_line}-L{self.end_line}"

    def text_for_embedding(self) -> str:
        prefix = f"# {self.heading}\n" if self.heading else ""
        return prefix + self.body


class Link(BaseModel):
    """One inferred edge: code symbol ↔ doc section."""

    model_config = ConfigDict(extra="forbid")

    symbol_qualified_name: str
    doc_section_id: str
    similarity: float = Field(ge=-1.0, le=1.0)


class Verdict(StrEnum):
    AUTO_FIX = "auto_fix"
    FLAG_FOR_REVIEW = "flag_for_review"
    SKIP = "skip"


class StalenessReport(BaseModel):
    """Verifier output for one (changed_symbol, candidate_section) pair."""

    model_config = ConfigDict(extra="forbid")

    symbol_qualified_name: str
    doc_section_id: str
    is_stale: bool
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    suggested_patch: str | None = None


class RepairProposal(BaseModel):
    """A concrete file edit derived from a StalenessReport."""

    model_config = ConfigDict(extra="forbid")

    file: str
    old_text: str
    new_text: str
    rationale: str
    confidence: float = Field(ge=0.0, le=1.0)
    verdict: Verdict


class ChangedSymbol(BaseModel):
    """Result of diffing a single file: which symbols changed."""

    model_config = ConfigDict(extra="forbid")

    symbol: CodeSymbol
    change_type: str  # "added", "modified", "removed"
    old_signature: str | None = None


class IndexEntry(BaseModel):
    """One row of the on-disk embedding index."""

    model_config = ConfigDict(extra="forbid")

    kind: str  # "symbol" or "section"
    key: str
    embedding: list[float]
    extra: dict[str, str] = Field(default_factory=dict)


def normalize_path(p: str | Path) -> str:
    """POSIX-style relative path. Removes leading './' and uses forward slashes."""
    s = str(p).replace("\\", "/")
    if s.startswith("./"):
        s = s[2:]
    return s
