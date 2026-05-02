from __future__ import annotations

from healdocs.diff.changes import (
    changed_symbols_between_sources,
    is_meaningful_change,
    kinds_of_interest,
)


def test_is_meaningful_change_skips_comment_and_blank_only() -> None:
    diff = (
        "--- a/foo.py\n+++ b/foo.py\n@@ -1,2 +1,4 @@\n"
        " def f():\n"
        "     pass\n"
        "+# explanatory comment only\n"
        "+\n"
    )
    assert is_meaningful_change(diff) is False


def test_is_meaningful_change_detects_real_edit() -> None:
    diff = (
        "--- a/foo.py\n+++ b/foo.py\n@@ -1,2 +1,3 @@\n"
        " def f():\n"
        "-    return 1\n"
        "+    return 2\n"
        "+    # extra\n"
    )
    assert is_meaningful_change(diff) is True


def test_changed_symbols_added_modified_removed() -> None:
    before = (
        "def keep():\n    return 1\n\n"
        "def renamed_old():\n    return 2\n\n"
        "def will_change(a):\n    return a\n"
    )
    after = (
        "def keep():\n    return 1\n\n"
        "def renamed_new():\n    return 2\n\n"
        "def will_change(a, b):\n    return a + b\n\n"
        "def added():\n    return 'hi'\n"
    )
    changes = changed_symbols_between_sources(file="src/x.py", before=before, after=after)
    by_name = {c.symbol.qualified_name: c.change_type for c in changes}
    assert by_name["renamed_old"] == "removed"
    assert by_name["renamed_new"] == "added"
    assert by_name["will_change"] == "modified"
    assert by_name["added"] == "added"
    assert "keep" not in by_name


def test_kinds_of_interest_keeps_functions_and_classes() -> None:
    before = "x = 1\n"
    after = "x = 1\n\ndef foo():\n    return 1\n"
    changes = changed_symbols_between_sources(file="x.py", before=before, after=after)
    keep = kinds_of_interest(changes)
    assert all(c.symbol.qualified_name == "foo" for c in keep)
    assert keep
