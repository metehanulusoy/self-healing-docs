"""self-healing-docs — auto-detect doc staleness from code diffs."""

from importlib import metadata

try:
    __version__ = metadata.version("self-healing-docs")
except metadata.PackageNotFoundError:  # pragma: no cover
    __version__ = "0.0.0+local"

__all__ = ["__version__"]
