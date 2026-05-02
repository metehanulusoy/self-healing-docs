from __future__ import annotations

import pytest

from healdocs.github.editor import apply_proposal_to_text
from healdocs.github.workflow import (
    create_or_update_pr,
    post_pr_review_comments,
)
from healdocs.models import RepairProposal, Verdict


def _proposal(old: str, new: str, file: str = "docs/x.md") -> RepairProposal:
    return RepairProposal(
        file=file,
        old_text=old,
        new_text=new,
        rationale="...",
        confidence=0.9,
        verdict=Verdict.AUTO_FIX,
    )


def test_apply_proposal_replaces_first_match() -> None:
    original = "intro\n\nold body\n\nold body again\n"
    proposal = _proposal("old body", "new body")
    out = apply_proposal_to_text(original, proposal)
    assert out == "intro\n\nnew body\n\nold body again\n"


def test_apply_proposal_tolerant_match_when_whitespace_differs() -> None:
    original = "intro\n\n  old body  \n\nrest\n"
    proposal = _proposal("old body", "new body")
    out = apply_proposal_to_text(original, proposal)
    assert "new body" in out
    assert "old body" not in out


def test_apply_proposal_returns_input_when_neither_match() -> None:
    original = "completely different text"
    proposal = _proposal("old body", "new body")
    assert apply_proposal_to_text(original, proposal) == original


def test_create_or_update_pr_requires_token() -> None:
    with pytest.raises(ValueError):
        create_or_update_pr(
            token="",
            repository="owner/repo",
            base_branch="main",
            head_branch="b",
            title="t",
            body="b",
            file_changes={},
        )


def test_create_or_update_pr_requires_owner_slash_repo() -> None:
    with pytest.raises(ValueError):
        create_or_update_pr(
            token="t",
            repository="bare",
            base_branch="main",
            head_branch="b",
            title="t",
            body="b",
            file_changes={},
        )


def test_post_pr_review_comments_returns_zero_when_no_flagged() -> None:
    n = post_pr_review_comments(
        token="t", repository="owner/repo", pr_number=1, proposals=[]
    )
    assert n == 0


def test_post_pr_review_comments_returns_zero_with_only_auto_fix() -> None:
    proposals = [
        RepairProposal(
            file="x.md",
            old_text="a",
            new_text="b",
            rationale="r",
            confidence=0.95,
            verdict=Verdict.AUTO_FIX,
        )
    ]
    n = post_pr_review_comments(
        token="t", repository="owner/repo", pr_number=1, proposals=proposals
    )
    assert n == 0
