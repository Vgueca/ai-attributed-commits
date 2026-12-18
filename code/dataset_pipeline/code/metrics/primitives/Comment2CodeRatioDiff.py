#!/usr/bin/env python3
"""
Comment2CodeRatioDiff.py
-------------------------
Fraction of diff content that is comment text.

Metric:
  - Comment2CodeRatio_LA/_LD/_ALL : comment_words / (comment_words + code_words)

Definitions:
  - A "comment-only" line is one whose first non-whitespace content is
    '//', '/*', '*', or '*/'.
  - Comment words are extracted from inline '//' tails and '/* ... */' blocks
    found anywhere in the diff lines.
  - Code words are words on non-comment-only lines (after stripping the
    comment tail from inline-commented lines).
  - Result is bounded in [0, 1]:
      * 0 when no comment words appear
      * 1 when every word in the diff is a comment word
      * 0 for empty input
"""

import logging
import re
from typing import List

logger = logging.getLogger("Comment2CodeRatioDiff")

# Matches the start of a comment-only line (after stripping leading whitespace)
_COMMENT_ONLY_RE = re.compile(r"^\s*(//|/\*|\*)")

# Matches a trailing // comment on a code line
_INLINE_COMMENT_RE = re.compile(r"//.*$")

# Matches /* ... */ blocks (including multi-line via DOTALL)
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)

# Matches string literals (double quotes) - handles escaped quotes
_STRING_LITERAL_RE = re.compile(r'"(?:[^"\\]|\\.)*"')


def _calculate_comment2code_ratio_from_lines(lines: List[str]) -> float:
    """
    Calculate the fraction of words in *lines* that are comment words.

    IMPORTANT: String literals are preserved (e.g., "http://example.com" is kept intact).

    Steps:
    1. Join lines into a single text block.
    2. Protect string literals by temporarily replacing them with placeholders.
    3. Extract and count words from block comments (/* ... */).
    4. Remove block comments from the text; then process remaining lines:
       - For comment-only lines (//, *): extract words, don't count as code.
       - For regular lines: strip trailing // comment tail, count remaining
         words as code words; count stripped comment tail words as comment words.
    5. Return comment_words / (comment_words + code_words), bounded in [0, 1].
       A comment-only diff saturates at 1.0; a code-only diff returns 0.0.
    """
    if not lines:
        return 0.0

    text = "\n".join(lines)
    if not text.strip():
        return 0.0

    # ── Step 0: Protect string literals ───────────────────────────────────────
    string_literals = []
    def save_string(match):
        string_literals.append(match.group(0))
        return f"__STRING_{len(string_literals) - 1}__"

    text_with_placeholders = _STRING_LITERAL_RE.sub(save_string, text)

    comment_words = 0

    # ── Step 1: extract block comment words ──────────────────────────────────
    for m in _BLOCK_COMMENT_RE.finditer(text_with_placeholders):
        comment_words += len(m.group(0).split())

    # Remove block comments from text before processing lines
    text_no_block = _BLOCK_COMMENT_RE.sub("", text_with_placeholders)
    remaining_lines = text_no_block.split("\n")

    # ── Step 2: process remaining lines ──────────────────────────────────────
    code_words = 0
    for line in remaining_lines:
        if _COMMENT_ONLY_RE.match(line):
            # Whole line is a comment: count its words as comment words
            comment_words += len(line.split())
        else:
            # Regular code line (possibly with inline // comment)
            inline_m = _INLINE_COMMENT_RE.search(line)
            if inline_m:
                code_part = line[: inline_m.start()]
                comment_part = line[inline_m.start():]
                code_words += len(code_part.split())
                comment_words += len(comment_part.split())
            else:
                code_words += len(line.split())

    total_words = comment_words + code_words
    return comment_words / total_words if total_words else 0.0
