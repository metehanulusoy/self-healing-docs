"""Cover create_or_update_pr / post_pr_review_comments by monkeypatching github.Github."""

from __future__ import annotations

from typing import Any

import pytest
from github import GithubException

from healdocs.github.workflow import create_or_update_pr, post_pr_review_comments
from healdocs.models import RepairProposal, Verdict


class _FakeContents:
    def __init__(self, sha: str = "abc123"):
        self.sha = sha


class _FakeBranch:
    def __init__(self) -> None:
        self.commit = type("c", (), {"sha": "basesha"})()


class _FakePR:
    def __init__(self, number: int = 7) -> None:
        self.number = number
        self.html_url = f"https://example/{number}"
        self.edited: dict[str, str] = {}
        self._comments: list[dict[str, Any]] = []
        self.body = ""

    def edit(self, *, title: str, body: str) -> None:
        self.edited = {"title": title, "body": body}

    def as_issue(self) -> _FakePR:
        return self

    def get_comments(self) -> list[Any]:
        return list(self._comments)

    def create_comment(self, body: str) -> None:
        self._comments.append(_FakeComment(body))


class _FakeComment:
    def __init__(self, body: str):
        self.body = body

    def edit(self, body: str) -> None:
        self.body = body


class _FakeRepo:
    def __init__(self, *, has_branch: bool = False, files: dict[str, _FakeContents] | None = None,
                 has_pr: bool = False) -> None:
        self._has_branch = has_branch
        self._files = files or {}
        self._has_pr = has_pr
        self.pr = _FakePR()
        self.created_files: list[tuple[str, str, str]] = []
        self.updated_files: list[tuple[str, str, str]] = []
        self.created_pr: dict[str, Any] | None = None

    def get_branch(self, name: str) -> _FakeBranch:
        return _FakeBranch()

    def get_git_ref(self, ref: str) -> Any:
        if not self._has_branch:
            raise GithubException(404, "no branch", None)
        return type("r", (), {"ref": ref})()

    def create_git_ref(self, ref: str, sha: str) -> None:
        pass

    def get_contents(self, path: str, ref: str) -> _FakeContents:
        if path not in self._files:
            raise GithubException(404, "missing", None)
        return self._files[path]

    def create_file(self, *, path: str, message: str, content: str, branch: str) -> None:
        self.created_files.append((path, message, content))
        self._files[path] = _FakeContents()

    def update_file(self, *, path: str, message: str, content: str, sha: str, branch: str) -> None:
        self.updated_files.append((path, message, content))

    def get_pulls(self, state: str, head: str) -> list[_FakePR]:
        return [self.pr] if self._has_pr else []

    def create_pull(self, *, title: str, body: str, head: str, base: str) -> _FakePR:
        self.created_pr = {"title": title, "body": body, "head": head, "base": base}
        return self.pr

    def get_pull(self, number: int) -> _FakePR:
        self.pr.number = number
        return self.pr


@pytest.fixture
def patched_github(monkeypatch: pytest.MonkeyPatch):
    repo = _FakeRepo()

    class _FakeGh:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, name: str) -> _FakeRepo:
            return repo

    monkeypatch.setattr("healdocs.github.workflow.Github", _FakeGh)
    return repo


def test_create_or_update_pr_creates_branch_files_and_pr(patched_github: _FakeRepo) -> None:
    result = create_or_update_pr(
        token="t",
        repository="owner/repo",
        base_branch="main",
        head_branch="self-healing-docs/42",
        title="docs: refresh",
        body="body",
        file_changes={"docs/x.md": "new content"},
    )
    assert result["number"] == 7
    assert ("docs/x.md", "docs: refresh docs/x.md to match code", "new content") in patched_github.created_files
    assert patched_github.created_pr is not None


def test_create_or_update_pr_updates_existing_pr(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _FakeRepo(has_branch=True, has_pr=True, files={"docs/x.md": _FakeContents()})

    class _FakeGh:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, name: str) -> _FakeRepo:
            return repo

    monkeypatch.setattr("healdocs.github.workflow.Github", _FakeGh)

    result = create_or_update_pr(
        token="t",
        repository="owner/repo",
        base_branch="main",
        head_branch="b",
        title="docs: refresh",
        body="body",
        file_changes={"docs/x.md": "new"},
    )
    assert result["number"] == 7
    # existing file path → update path
    assert any(p == "docs/x.md" for p, _m, _c in repo.updated_files)
    # existing PR → edited, not created
    assert repo.pr.edited["title"] == "docs: refresh"


def test_post_pr_review_comments_creates_one(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _FakeRepo()

    class _FakeGh:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, name: str) -> _FakeRepo:
            return repo

    monkeypatch.setattr("healdocs.github.workflow.Github", _FakeGh)
    proposals = [
        RepairProposal(
            file="docs/x.md",
            old_text="a",
            new_text="b",
            rationale="needs review",
            confidence=0.7,
            verdict=Verdict.FLAG_FOR_REVIEW,
        )
    ]
    n = post_pr_review_comments(token="t", repository="owner/repo", pr_number=42, proposals=proposals)
    assert n == 1
    bodies = [c.body for c in repo.pr.get_comments()]
    assert any("self-healing-docs: review-flag" in b for b in bodies)


def test_post_pr_review_comments_updates_existing(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _FakeRepo()
    repo.pr._comments.append(
        _FakeComment("<!-- self-healing-docs: review-flag -->\nold body")
    )

    class _FakeGh:
        def __init__(self, token: str) -> None:
            self.token = token

        def get_repo(self, name: str) -> _FakeRepo:
            return repo

    monkeypatch.setattr("healdocs.github.workflow.Github", _FakeGh)
    proposals = [
        RepairProposal(
            file="docs/x.md",
            old_text="a",
            new_text="b",
            rationale="needs review",
            confidence=0.7,
            verdict=Verdict.FLAG_FOR_REVIEW,
        )
    ]
    n = post_pr_review_comments(token="t", repository="owner/repo", pr_number=42, proposals=proposals)
    assert n == 1
    body = repo.pr.get_comments()[0].body
    assert "self-healing-docs: review-flag" in body
    assert "needs review" in body
