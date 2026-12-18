#!/usr/bin/env python3
"""
CharacterCountDiff.py
----------------------
Character count metrics derived from diff lines.

Metrics:
  - CharacterCount_LA/_LD/_ALL          : sum of len(line) for all diff lines
  - CharacterCountNoComments_LA/_LD/_ALL: same but after removing comment-only lines

"Comment-only" lines are defined as lines whose first non-whitespace content
starts with '//', '/*', '*', or '*/' — identical to the definition used by
_strip_comment_only_lines in metrics_utils.py.
"""

import logging
import re
from typing import List

logger = logging.getLogger("CharacterCountDiff")

_COMMENT_ONLY_RE = re.compile(r"^\s*(//|/\*|\*)")
# Matches trailing // comment on a code line
_INLINE_COMMENT_RE = re.compile(r"//.*$")
# Matches /* ... */ blocks (including multi-line via DOTALL)
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
# Matches string literals (double quotes) - handles escaped quotes
_STRING_LITERAL_RE = re.compile(r'"(?:[^"\\]|\\.)*"')


def _strip_comment_only_lines(lines: List[str]) -> List[str]:
    """Remove lines that consist solely of comment syntax."""
    return [line for line in lines if not _COMMENT_ONLY_RE.match(line)]


def _strip_all_comments_from_lines(lines: List[str]) -> List[str]:
    """
    Remove all comments from lines: block comments (/* ... */),
    inline comments (// ...), and comment-only lines.

    IMPORTANT: String literals are preserved (e.g., "http://example.com" is kept intact).

    Returns a list of lines with only code content.
    """
    if not lines:
        return []

    # Join lines to handle multi-line block comments
    text = "\n".join(lines)

    # Step 1: Temporarily replace string literals with placeholders to protect them
    string_literals = []
    def save_string(match):
        string_literals.append(match.group(0))
        return f"__STRING_{len(string_literals) - 1}__"

    text_with_placeholders = _STRING_LITERAL_RE.sub(save_string, text)

    # Step 2: Remove all block comments /* ... */
    text_no_blocks = _BLOCK_COMMENT_RE.sub("", text_with_placeholders)

    # Step 3: Split back into lines and process each
    result_lines = []
    for line in text_no_blocks.split("\n"):
        # Skip comment-only lines
        if _COMMENT_ONLY_RE.match(line):
            continue

        # Remove inline // comments and trailing whitespace
        line_no_inline = _INLINE_COMMENT_RE.sub("", line).rstrip()

        # Only keep non-empty lines (after stripping comments)
        if line_no_inline:
            result_lines.append(line_no_inline)

    # Step 4: Restore string literals in the result
    restored_lines = []
    for line in result_lines:
        restored_line = line
        for i, literal in enumerate(string_literals):
            restored_line = restored_line.replace(f"__STRING_{i}__", literal)
        restored_lines.append(restored_line)

    return restored_lines


def _calculate_character_count_from_lines(lines: List[str]) -> float:
    """
    Total character count across all diff lines (including comment-only lines).

    Returns 0.0 for an empty line list.
    """
    if not lines:
        return 0.0
    return float(sum(len(line) for line in lines))


def _calculate_character_count_no_comments_from_lines(lines: List[str]) -> float:
    """
    Total character count after removing ALL comments from the diff.

    This removes:
    - Block comments: /* ... */
    - Inline comments: // ...
    - Comment-only lines: //, /*, *

    Only pure code characters are counted.

    Returns 0.0 for an empty line list.
    """
    if not lines:
        return 0.0
    code_lines = _strip_all_comments_from_lines(lines)
    return float(sum(len(line) for line in code_lines))
