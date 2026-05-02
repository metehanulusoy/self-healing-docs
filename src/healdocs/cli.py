"""CLI entry point. Two main commands: `index` and `check`."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Iterable
from pathlib import Path

import click

from .config import Settings, load_settings
from .diff.changes import (
    changed_symbols_between_sources,
    is_meaningful_change,
    kinds_of_interest,
)
from .github.editor import apply_proposal_to_text
from .github.workflow import create_or_update_pr, post_pr_review_comments
from .linker import build_or_update_index
from .llm_client import LLMClient
from .logging import configure as configure_logging
from .logging import get_logger
from .models import (
    ChangedSymbol,
    DocSection,
    RepairProposal,
    Verdict,
)
from .parser import parse_markdown_file
from .repair import propose_repair_async, verify_staleness_async
from .store import EmbeddingIndex
from .store.index import content_hash

log = get_logger(__name__)


@click.group()
@click.option("--log-level", default="INFO")
def main(log_level: str) -> None:
    """self-healing-docs CLI."""
    configure_logging(log_level)


@main.command("index")
def index_cmd() -> None:
    """Build or refresh the embedding index in place."""
    settings = load_settings()
    if not settings.openai_api_key:
        click.echo("HEALDOCS_OPENAI_API_KEY is required", err=True)
        sys.exit(1)
    asyncio.run(_index(settings))


@main.command("check")
@click.option("--diff-file", "diff_file", type=click.Path(path_type=Path, exists=True),
              help="Optional unified-diff file. If omitted, the action mode reads the PR diff.")
@click.option("--before-dir", "before_dir", type=click.Path(path_type=Path, exists=True),
              help="Directory containing the 'before' snapshot of changed files.")
@click.option("--after-dir", "after_dir", type=click.Path(path_type=Path, exists=True),
              help="Directory containing the 'after' snapshot of changed files (defaults to the working tree).")
@click.option("--changed-files", "changed_files_text", default="",
              help="Comma-separated list of changed Python files (relative paths).")
@click.option("--apply", "apply_pr", is_flag=True,
              help="Open or update a PR with auto-fix proposals.")
def check_cmd(
    diff_file: Path | None,
    before_dir: Path | None,
    after_dir: Path | None,
    changed_files_text: str,
    apply_pr: bool,
) -> None:
    """Detect doc staleness from a code diff. Optionally open a PR with fixes."""
    settings = load_settings()
    if not settings.openai_api_key:
        click.echo("HEALDOCS_OPENAI_API_KEY is required", err=True)
        sys.exit(1)
    if diff_file is not None and not is_meaningful_change(diff_file.read_text(encoding="utf-8")):
        click.echo("no meaningful code change in diff — skipping")
        return

    changed_files = [
        f.strip() for f in changed_files_text.split(",") if f.strip()
    ] if changed_files_text else []
    proposals = asyncio.run(
        _check(settings, before_dir, after_dir, changed_files)
    )
    auto_fix = [p for p in proposals if p.verdict is Verdict.AUTO_FIX]
    flagged = [p for p in proposals if p.verdict is Verdict.FLAG_FOR_REVIEW]
    click.echo(f"auto_fix={len(auto_fix)} flagged={len(flagged)}")
    if not apply_pr:
        for p in proposals:
            click.echo(f"  [{p.verdict.value}] {p.file} (conf={p.confidence:.2f}) — {p.rationale}")
        return

    if not (settings.github_token and settings.github_repository):
        click.echo("HEALDOCS_GITHUB_TOKEN/REPOSITORY required for --apply", err=True)
        sys.exit(1)

    if auto_fix:
        file_changes = _materialize_file_changes(settings.repo_root, auto_fix)
        head_branch = f"{settings.head_branch_prefix}{settings.pr_number or 'main'}"
        result = create_or_update_pr(
            token=settings.github_token,
            repository=settings.github_repository,
            base_branch=settings.base_branch,
            head_branch=head_branch,
            title="docs: refresh sections to match recent code changes",
            body=_pr_body(auto_fix),
            file_changes=file_changes,
        )
        click.echo(f"opened PR #{result['number']}: {result['html_url']}")

    if flagged and settings.pr_number:
        n = post_pr_review_comments(
            token=settings.github_token,
            repository=settings.github_repository,
            pr_number=settings.pr_number,
            proposals=flagged,
        )
        click.echo(f"posted review summary covering {n} flagged section(s)")


# ----- internals -----------------------------------------------------------


async def _index(settings: Settings) -> None:
    code_files = _glob(settings.repo_root, settings.code_globs)
    docs_files = _glob(settings.repo_root, settings.docs_globs)
    client = LLMClient(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        timeout_s=settings.request_timeout_s,
        max_retries=settings.max_retries,
    )
    index = EmbeddingIndex(settings.index_path)
    try:
        await build_or_update_index(
            client=client,
            embedding_model=settings.embedding_model,
            code_files=code_files,
            docs_files=docs_files,
            index=index,
        )
    finally:
        await client.aclose()
    click.echo(f"index has {len(index)} entries at {settings.index_path}")


async def _check(
    settings: Settings,
    before_dir: Path | None,
    after_dir: Path | None,
    changed_files: list[str],
) -> list[RepairProposal]:
    after_root = after_dir or settings.repo_root
    code_files = _glob(after_root, settings.code_globs)
    docs_files = _glob(settings.repo_root, settings.docs_globs)

    client = LLMClient(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        timeout_s=settings.request_timeout_s,
        max_retries=settings.max_retries,
    )
    index = EmbeddingIndex(settings.index_path)
    proposals: list[RepairProposal] = []
    try:
        await build_or_update_index(
            client=client,
            embedding_model=settings.embedding_model,
            code_files=code_files,
            docs_files=docs_files,
            index=index,
        )

        changes: list[ChangedSymbol] = []
        files_to_diff = changed_files or [
            str(p.relative_to(settings.repo_root)) for p in code_files
        ]
        for rel in files_to_diff:
            after_path = after_root / rel
            before_path = (before_dir / rel) if before_dir is not None else None
            after_text = after_path.read_text(encoding="utf-8") if after_path.exists() else None
            before_text = (
                before_path.read_text(encoding="utf-8")
                if before_path is not None and before_path.exists()
                else None
            )
            changes.extend(
                changed_symbols_between_sources(
                    file=rel, before=before_text, after=after_text,
                )
            )
        changes = kinds_of_interest(changes)
        if not changes:
            return proposals

        sections_by_id: dict[str, DocSection] = {}
        for f in docs_files:
            for sec in parse_markdown_file(f):
                sections_by_id[sec.section_id] = sec

        for change in changes:
            text = change.symbol.text_for_embedding()
            embedding = (await client.embed_batch(settings.embedding_model, [text]))[0]
            top_sections = index.search(embedding, kind="section", top_k=3)
            for section_entry, _score in top_sections:
                section = sections_by_id.get(section_entry.key)
                if section is None:
                    continue
                report = await verify_staleness_async(
                    client=client,
                    repair_model=settings.repair_model,
                    change=change,
                    section=section,
                )
                if not report.is_stale:
                    continue
                proposal = await propose_repair_async(
                    client=client,
                    repair_model=settings.repair_model,
                    style_check_model=settings.style_check_model,
                    change=change,
                    section=section,
                    report=report,
                    auto_fix_threshold=settings.auto_fix_threshold,
                    flag_threshold=settings.flag_threshold,
                )
                if proposal is not None:
                    proposals.append(proposal)
    finally:
        await client.aclose()
    return proposals


def _glob(root: Path, patterns: Iterable[str]) -> list[Path]:
    results: list[Path] = []
    for pattern in patterns:
        results.extend(sorted(root.glob(pattern)))
    return [p for p in results if p.is_file()]


def _materialize_file_changes(
    repo_root: Path, proposals: list[RepairProposal]
) -> dict[str, str]:
    files: dict[str, str] = {}
    for p in proposals:
        path = repo_root / p.file
        original = path.read_text(encoding="utf-8") if path.exists() else ""
        new = apply_proposal_to_text(files.get(p.file, original), p)
        if new != (files.get(p.file, original)):
            files[p.file] = new
    # Annotate each result with its hash so debug logs are actionable.
    log.info("github.pr.materialized", n_files=len(files), digest=content_hash("|".join(files)))
    return files


def _pr_body(proposals: list[RepairProposal]) -> str:
    rows = "\n".join(
        f"- `{p.file}` (confidence {p.confidence:.2f}) — {p.rationale}" for p in proposals
    )
    return (
        "<!-- self-healing-docs: auto-fix -->\n"
        "### 🩹 self-healing-docs auto-fix\n\n"
        "These doc sections were updated to match recent code changes. "
        "Please review the diff carefully — confidence is measured but not infallible.\n\n"
        f"{rows}\n"
    )


if __name__ == "__main__":  # pragma: no cover
    main()
