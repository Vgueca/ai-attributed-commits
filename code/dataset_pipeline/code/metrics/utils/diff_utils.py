#!/usr/bin/env python3
"""
utils/diff_utils.py
-------------------
Helpers to extract diff lines and hunk information from pydriller modified-file objects.
"""
from utils.regex_utils import _RE_HUNK_HEADER


def _get_added_lines(java_mods: list) -> list:
    """Collect all lines added in a commit across Java files."""
    lines = []
    for mf in java_mods:
        if mf.diff_parsed and "added" in mf.diff_parsed:
            lines.extend(line[1] for line in mf.diff_parsed["added"])
    return lines


def _get_deleted_lines(java_mods: list) -> list:
    """Collect all lines deleted in a commit across Java files."""
    lines = []
    for mf in java_mods:
        if mf.diff_parsed and "deleted" in mf.diff_parsed:
            lines.extend(line[1] for line in mf.diff_parsed["deleted"])
    return lines


def _get_all_changed_lines(java_mods: list) -> list:
    """Collect added + deleted lines across Java files."""
    return _get_added_lines(java_mods) + _get_deleted_lines(java_mods)


def _get_lines_per_file(java_mods: list, scope: str) -> list:
    """Return list-of-lists: one sub-list of lines per Java file.

    scope: 'added' | 'deleted' | 'all'
    """
    result = []
    for mf in java_mods:
        lines = []
        if scope in ("added", "all") and mf.diff_parsed and "added" in mf.diff_parsed:
            lines.extend(line[1] for line in mf.diff_parsed["added"])
        if scope in ("deleted", "all") and mf.diff_parsed and "deleted" in mf.diff_parsed:
            lines.extend(line[1] for line in mf.diff_parsed["deleted"])
        result.append(lines)
    return result


def _get_hunks_per_file(java_mods: list) -> list:
    """Return hunk count per Java file (number of @@ markers in diff)."""
    return [
        sum(1 for line in (m.diff or "").split('\n') if line.startswith('@@'))
        for m in java_mods
    ]


def _get_hunk_lengths(java_mods: list) -> list:
    """Return list of hunk sizes (added + deleted lines per hunk) across Java files."""
    lengths = []
    for mf in java_mods:
        diff = mf.diff or ""
        parts = _RE_HUNK_HEADER.split(diff)
        for part in parts[1:]:  # skip content before first hunk header
            added = sum(
                1 for l in part.split("\n")
                if l.startswith("+") and not l.startswith("+++")
            )
            deleted = sum(
                1 for l in part.split("\n")
                if l.startswith("-") and not l.startswith("---")
            )
            lengths.append(added + deleted)
    return lengths
