#!/usr/bin/env python3
"""
utils/line_utils.py
-------------------
General-purpose line filtering helpers used by metric handlers.
"""
from utils.regex_utils import _RE_COMMENT_ONLY


def _strip_comment_only_lines(lines: list) -> list:
    """Remove lines whose entire content is a comment (// or /* ... */ lines).

    Lines with inline comments like 'foo(); // comment' are kept whole.
    Used by whitespace/length metrics so that comment prose doesn't skew results.
    """
    return [l for l in lines if not _RE_COMMENT_ONLY.match(l)]
