"""GitHub PR / branch / comment helpers (sync, run once at end of Action)."""

from .editor import apply_proposal_to_text
from .workflow import (
    create_or_update_pr,
    post_pr_review_comments,
)

__all__ = [
    "apply_proposal_to_text",
    "create_or_update_pr",
    "post_pr_review_comments",
]
