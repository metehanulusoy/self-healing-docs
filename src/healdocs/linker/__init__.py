"""Link inference: code symbol → relevant doc sections."""

from .linker import build_or_update_index, find_related_sections

__all__ = ["build_or_update_index", "find_related_sections"]
