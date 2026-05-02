"""Apply a `RepairProposal` to a file string. Pure function — easy to test."""

from __future__ import annotations

from ..models import RepairProposal


def apply_proposal_to_text(original_text: str, proposal: RepairProposal) -> str:
    """Replace the first occurrence of `proposal.old_text` with `proposal.new_text`.

    We use first-occurrence replacement (not all-occurrences) to keep accidental
    duplicates safe. The caller is expected to feed proposals in deterministic
    file order so multiple edits to the same file compound predictably.
    """
    if proposal.old_text not in original_text:
        # The doc section's body wasn't found verbatim — most likely a CRLF or
        # trimmed-trailing-newline mismatch. Try a tolerant fallback: match on
        # stripped content, but preserve surrounding whitespace from the original.
        return _tolerant_replace(original_text, proposal.old_text, proposal.new_text)
    return original_text.replace(proposal.old_text, proposal.new_text, 1)


def _tolerant_replace(original: str, old: str, new: str) -> str:
    stripped_old = old.strip()
    if not stripped_old:
        return original
    idx = original.find(stripped_old)
    if idx == -1:
        return original  # bail out: caller will see no diff and skip
    return original[:idx] + new.strip() + original[idx + len(stripped_old) :]
