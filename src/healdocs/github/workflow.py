"""Branch + PR creation, plus per-section review comments for low-confidence cases.

We do NOT use `git` shell-out: PyGithub talks to the REST API directly, which
keeps the Action's runtime image small and means the same code works against
GitHub Enterprise without changes. The two operations we need are:

- Create or update a branch with the new file content.
- Open a PR (or update an existing one matching `<head_branch_prefix><pr_number>`).
- Post review comments on the original PR for FLAG_FOR_REVIEW proposals.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from github import Github, GithubException

from ..logging import get_logger
from ..models import RepairProposal, Verdict

log = get_logger(__name__)


def create_or_update_pr(
    *,
    token: str,
    repository: str,
    base_branch: str,
    head_branch: str,
    title: str,
    body: str,
    file_changes: dict[str, str],
) -> dict[str, Any]:
    """Create a branch (if missing), push file_changes, open or update a PR.

    `file_changes` maps repo-relative paths → new file content (full text).
    """
    if not token:
        raise ValueError("token is required")
    if "/" not in repository:
        raise ValueError("repository must be 'owner/repo'")

    gh = Github(token)
    repo = gh.get_repo(repository)
    base = repo.get_branch(base_branch)
    base_sha = base.commit.sha

    # Branch.
    ref_name = f"refs/heads/{head_branch}"
    try:
        repo.get_git_ref(f"heads/{head_branch}")
    except GithubException:
        repo.create_git_ref(ref=ref_name, sha=base_sha)

    # File updates: one commit per file, on the working branch.
    for path, new_content in file_changes.items():
        try:
            existing = repo.get_contents(path, ref=head_branch)
        except GithubException:
            existing = None
        if existing is None:
            repo.create_file(
                path=path,
                message=f"docs: refresh {path} to match code",
                content=new_content,
                branch=head_branch,
            )
        elif isinstance(existing, list):  # pragma: no cover — directory hit
            continue
        else:
            repo.update_file(
                path=path,
                message=f"docs: refresh {path} to match code",
                content=new_content,
                sha=existing.sha,
                branch=head_branch,
            )

    # PR.
    open_prs = list(repo.get_pulls(state="open", head=f"{repository.split('/')[0]}:{head_branch}"))
    if open_prs:
        pr = open_prs[0]
        pr.edit(title=title, body=body)
    else:
        pr = repo.create_pull(title=title, body=body, head=head_branch, base=base_branch)

    log.info("github.pr.upserted", number=pr.number, html_url=pr.html_url)
    return {"number": pr.number, "html_url": pr.html_url}


def post_pr_review_comments(
    *,
    token: str,
    repository: str,
    pr_number: int,
    proposals: Iterable[RepairProposal],
) -> int:
    """Post one issue comment on `pr_number` summarizing FLAG_FOR_REVIEW proposals.

    We use a single comment rather than per-line review threads because the
    proposals reference doc files that aren't part of the original PR's diff;
    GitHub rejects review-line comments against unchanged files.
    """
    flagged = [p for p in proposals if p.verdict is Verdict.FLAG_FOR_REVIEW]
    if not flagged:
        return 0
    body_lines = [
        "<!-- self-healing-docs: review-flag -->",
        "### 📝 self-healing-docs — sections that may be stale",
        "",
        "The following docs sections look stale relative to this PR's code changes, "
        "but my confidence is below the auto-fix threshold. Please review and update manually.",
        "",
    ]
    for p in flagged:
        body_lines.append(
            f"- **`{p.file}`** (confidence {p.confidence:.2f}) — {p.rationale}"
        )

    gh = Github(token)
    repo = gh.get_repo(repository)
    pr = repo.get_pull(pr_number)
    issue = pr.as_issue()

    body = "\n".join(body_lines)
    existing = next(
        (c for c in issue.get_comments() if c.body and "<!-- self-healing-docs: review-flag -->" in c.body),
        None,
    )
    if existing is not None:
        existing.edit(body)
    else:
        issue.create_comment(body)
    return len(flagged)
