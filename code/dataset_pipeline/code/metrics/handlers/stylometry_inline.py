#!/usr/bin/env python3
"""Measure comments and formatting on added, deleted or combined lines.
Hunk counts and trailing whitespace need the original diff.
"""
import re
import numpy as np

from context import CommitContext
from utils.diff_utils import (
    _get_deleted_lines, _get_all_changed_lines,
    _get_hunks_per_file, _get_hunk_lengths,
)
from utils.comment_utils import _extract_comments, _extract_comments_by_type, _strip_strings_and_chars
from utils.line_utils import _strip_comment_only_lines
from utils.regex_utils import (
    _RE_MULTI_LINE_COMMENT,
    _RE_NO_SPACE_BEFORE_PAREN,
    _RE_SINGLE_LINE_COMMENT,
    _RE_SPACE_BEFORE_PAREN,
)


# Section 1 — Primitives: f(lines) -> float
#
# All primitives below take a single positional argument (a list of strings)
# and return a single float. They never look at git state, hunks, or raw
# diff text — only at the lines they are given.
#
# Pre-comment-stripping is the caller's responsibility (the orchestrator
# does it before passing). Comment-density primitives intentionally see
# the un-stripped lines so they can count comment characters.


# Line length

def _avg_line_length_from(lines):
    lengths = [len(l) for l in lines if l.strip()]
    return float(np.mean(lengths)) if lengths else 0.0


def _std_line_length_from(lines):
    lengths = [len(l) for l in lines if l.strip()]
    return float(np.std(lengths, ddof=0)) if lengths else 0.0


def _max_line_length_from(lines):
    lengths = [len(l) for l in lines if l.strip()]
    return float(max(lengths)) if lengths else 0.0


def _min_line_length_from(lines):
    lengths = [len(l) for l in lines if l.strip()]
    return float(min(lengths)) if lengths else 0.0


# Tabs / spaces / empty-line density

def _tabs_density_from(lines):
    text = "\n".join(lines)
    total = sum(len(l) for l in lines)
    return text.count("\t") / total if total else 0.0


def _max_tabs_from(lines):
    counts = [l.count("\t") for l in lines if l]
    return float(max(counts)) if counts else 0.0


def _min_tabs_from(lines):
    counts = [l.count("\t") for l in lines if l]
    return float(min(counts)) if counts else 0.0


def _avg_tabs_from(lines):
    counts = [l.count("\t") for l in lines if l]
    return float(np.mean(counts)) if counts else 0.0


def _std_tabs_from(lines):
    counts = [l.count("\t") for l in lines if l]
    return float(np.std(counts, ddof=0)) if len(counts) > 1 else 0.0


def _spaces_density_from(lines):
    text = "\n".join(lines)
    total = sum(len(l) for l in lines)
    return text.count(" ") / total if total else 0.0


def _max_spaces_from(lines):
    counts = [l.count(" ") for l in lines if l]
    return float(max(counts)) if counts else 0.0


def _min_spaces_from(lines):
    counts = [l.count(" ") for l in lines if l]
    return float(min(counts)) if counts else 0.0


def _avg_spaces_from(lines):
    counts = [l.count(" ") for l in lines if l]
    return float(np.mean(counts)) if counts else 0.0


def _std_spaces_from(lines):
    counts = [l.count(" ") for l in lines if l]
    return float(np.std(counts, ddof=0)) if len(counts) > 1 else 0.0


def _empty_lines_density_from(lines):
    if not lines:
        return 0.0
    return sum(1 for l in lines if not l.strip()) / len(lines)


def _max_empty_lines_consecutive_from(lines):
    max_run = cur = 0
    for l in lines:
        if not l.strip():
            cur += 1
            if cur > max_run:
                max_run = cur
        else:
            cur = 0
    return float(max_run)


# Whitespace ratio

def _white_space_ratio_from(lines):
    # Honest ratio (whitespace chars / non-whitespace chars), NOT a proportion.
    # Range is [0, +inf) — a heavily indented block can exceed 1.0. Callers
    # that need a proportion in [0, 1] should use a different metric.
    text = "\n".join(lines)
    total = len(text)
    ws = text.count("\t") + text.count(" ") + text.count("\n")
    non_ws = total - ws
    return ws / non_ws if total > 0 and non_ws > 0 else 0.0


def _max_whitespaces_from(lines):
    # Count `\t + space` per line — NOT `\n`. Lines from diff_parsed are
    # already split, so embedded `\n` is rare and would skew the per-line
    # max in surprising ways. Symmetric with `_min_whitespaces_from`.
    counts = [l.count("\t") + l.count(" ") for l in lines if l]
    return float(max(counts)) if counts else 0.0


def _min_whitespaces_from(lines):
    counts = [l.count("\t") + l.count(" ") for l in lines if l]
    return float(min(counts)) if counts else 0.0


def _avg_whitespaces_from(lines):
    counts = [l.count("\t") + l.count(" ") for l in lines if l]
    return float(np.mean(counts)) if counts else 0.0


def _std_whitespaces_from(lines):
    counts = [l.count("\t") + l.count(" ") for l in lines if l]
    return float(np.std(counts, ddof=0)) if len(counts) > 1 else 0.0


# Comment density / length (lines must NOT be comment-stripped)

def _replace_comments_with_space(text: str) -> str:
    stripped = _strip_strings_and_chars(text)
    no_block = _RE_MULTI_LINE_COMMENT.sub(" ", stripped)
    return _RE_SINGLE_LINE_COMMENT.sub(" ", no_block)


def _comment_density_chars_from(lines):
    # Numerator counts characters from the joined text (block comments include
    # internal newlines). Denominator must use the same convention — the joined
    # text length — so the ratio stays bounded in [0, 1].
    text = "\n".join(lines)
    total = len(text)
    if not total:
        return 0.0
    bc, lc = _extract_comments(text)
    return (sum(len(c) for c in bc) + sum(len(c) for c in lc)) / total


def _comment_density_words_from(lines):
    text = "\n".join(lines)
    bc, lc = _extract_comments(text)
    comment_words = sum(len(c.split()) for c in bc) + sum(len(c.split()) for c in lc)
    if not comment_words:
        return 0.0
    code_text = _replace_comments_with_space(text)
    code_words = len(code_text.split())
    total = comment_words + code_words
    return comment_words / total if total else 0.0


def _avg_comment_length_from(lines):
    text = "\n".join(lines)
    bc, lc = _extract_comments(text)
    comments = bc + lc
    return float(np.mean([len(c.strip()) for c in comments])) if comments else 0.0


def _std_comment_length_from(lines):
    text = "\n".join(lines)
    bc, lc = _extract_comments(text)
    comments = bc + lc
    lengths = [len(c.strip()) for c in comments]
    return float(np.std(lengths, ddof=0)) if len(lengths) > 1 else 0.0


def _max_comment_length_from(lines):
    text = "\n".join(lines)
    bc, lc = _extract_comments(text)
    comments = bc + lc
    lengths = [len(c.strip()) for c in comments]
    return float(max(lengths)) if lengths else 0.0


def _min_comment_length_from(lines):
    text = "\n".join(lines)
    bc, lc = _extract_comments(text)
    comments = bc + lc
    lengths = [len(c.strip()) for c in comments]
    return float(min(lengths)) if lengths else 0.0


def _avg_comment_length_line_from(lines):
    text = "\n".join(lines)
    _, _, lc = _extract_comments_by_type(text)
    return float(np.mean([len(c.strip()) for c in lc])) if lc else 0.0


def _std_comment_length_line_from(lines):
    text = "\n".join(lines)
    _, _, lc = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in lc]
    return float(np.std(lengths, ddof=0)) if len(lengths) > 1 else 0.0


def _max_comment_length_line_from(lines):
    text = "\n".join(lines)
    _, _, lc = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in lc]
    return float(max(lengths)) if lengths else 0.0


def _min_comment_length_line_from(lines):
    text = "\n".join(lines)
    _, _, lc = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in lc]
    return float(min(lengths)) if lengths else 0.0


def _avg_comment_length_block_from(lines):
    text = "\n".join(lines)
    _, bc, _ = _extract_comments_by_type(text)
    return float(np.mean([len(c.strip()) for c in bc])) if bc else 0.0


def _std_comment_length_block_from(lines):
    text = "\n".join(lines)
    _, bc, _ = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in bc]
    return float(np.std(lengths, ddof=0)) if len(lengths) > 1 else 0.0


def _max_comment_length_block_from(lines):
    text = "\n".join(lines)
    _, bc, _ = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in bc]
    return float(max(lengths)) if lengths else 0.0


def _min_comment_length_block_from(lines):
    text = "\n".join(lines)
    _, bc, _ = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in bc]
    return float(min(lengths)) if lengths else 0.0


def _avg_comment_length_javadoc_from(lines):
    text = "\n".join(lines)
    jd, _, _ = _extract_comments_by_type(text)
    return float(np.mean([len(c.strip()) for c in jd])) if jd else 0.0


def _std_comment_length_javadoc_from(lines):
    text = "\n".join(lines)
    jd, _, _ = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in jd]
    return float(np.std(lengths, ddof=0)) if len(lengths) > 1 else 0.0


def _max_comment_length_javadoc_from(lines):
    text = "\n".join(lines)
    jd, _, _ = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in jd]
    return float(max(lengths)) if lengths else 0.0


def _min_comment_length_javadoc_from(lines):
    text = "\n".join(lines)
    jd, _, _ = _extract_comments_by_type(text)
    lengths = [len(c.strip()) for c in jd]
    return float(min(lengths)) if lengths else 0.0


def _inline_comment_density_from(lines):
    """Fraction of comment chars that belong to line (``//``) comments."""
    text = "\n".join(lines)
    jd, bc, lc = _extract_comments_by_type(text)
    total = sum(len(c) for c in jd) + sum(len(c) for c in bc) + sum(len(c) for c in lc)
    return sum(len(c) for c in lc) / total if total else 0.0


def _block_comment_density_from(lines):
    """Fraction of comment chars that belong to block (``/* */``) comments."""
    text = "\n".join(lines)
    jd, bc, lc = _extract_comments_by_type(text)
    total = sum(len(c) for c in jd) + sum(len(c) for c in bc) + sum(len(c) for c in lc)
    return sum(len(c) for c in bc) / total if total else 0.0


def _javadoc_comment_density_from(lines):
    """Fraction of comment chars that belong to javadoc (``/** */``) comments."""
    text = "\n".join(lines)
    jd, bc, lc = _extract_comments_by_type(text)
    total = sum(len(c) for c in jd) + sum(len(c) for c in bc) + sum(len(c) for c in lc)
    return sum(len(c) for c in jd) / total if total else 0.0


# Brace placement / parenthesis spacing

def _new_line_before_open_brace_from(lines):
    """Allman-style: fraction of ``{`` preceded by a newline.

    String and char literal contents are stripped first so that braces
    inside literals (e.g. ``"{ fake }"``) do not affect the ratio.
    Control-flow keywords (``if``, ``while`` etc.) and method-declaration
    headers are treated the same as any other line ending in ``{`` —
    only the immediately-preceding non-space/tab character matters.
    """
    text = _strip_strings_and_chars("\n".join(lines))
    braces = []
    for i, c in enumerate(text):
        if c == "{":
            j = i - 1
            while j >= 0 and text[j] in " \t":
                j -= 1
            braces.append(j < 0 or text[j] == "\n")
    return float(sum(braces)) / len(braces) if braces else 0.0


def _space_before_paren_ratio(lines):
    """Ratio of ``word (`` (with space) over (``word (`` + ``word(``).

    Numerator: regex matches of ``\\b\\w+\\s+\\(`` (any word followed by
    at least one whitespace then an open paren).
    Denominator: ``with_space + no_space`` where ``no_space`` counts
    ``\\b\\w+\\(`` matches (word immediately followed by paren).

    String and char literal contents are stripped first so parens inside
    literals (e.g. ``"foo(x)"``) do not affect the ratio.

    Note: control-flow keywords (``if``, ``while``, ``for``, etc.) DO
    contribute to the numerator/denominator. They are not systematically
    forced to have a space — different projects style them differently
    — so we treat them as ordinary word-paren patterns. Returns 0.0 on
    inputs with no word-paren patterns at all.
    """
    text = _strip_strings_and_chars("\n".join(lines))
    with_space = len(_RE_SPACE_BEFORE_PAREN.findall(text))
    no_space = len(_RE_NO_SPACE_BEFORE_PAREN.findall(text))
    total = with_space + no_space
    return with_space / total if total > 0 else 0.0


def _trailing_ws_ratio(lines):
    """Fraction of lines whose right-strip differs from the original.

    Note: this primitive does NOT strip comment-only lines. The public
    ``TrailingWhiteSpace_*`` metrics route through ``_trailing_ws_la /
    _ld / _all``, which apply ``_strip_comment_only_lines`` before
    calling this helper. Direct primitive calls and public metric values
    can therefore differ on diffs containing comment-only lines."""
    if not lines:
        return 0.0
    return sum(1 for l in lines if l != l.rstrip()) / len(lines)


# Section 2 — Java-mods specials (need raw mods / raw diff text)
#
# Some metrics cannot be expressed as a pure function over a pre-extracted
# line list:
#   - Hunk metrics need the structural ``mf.diff`` strings to count hunks.
#   - TrailingWhiteSpace must read the raw unified diff because pydriller
#     strips trailing whitespace from ``diff_parsed``.


_RE_HUNK_BODY = re.compile(r"^@@.*?@@(.*?)(?=^@@|\Z)", re.MULTILINE | re.DOTALL)


def _changed_lines_from_raw_diff(java_mods, sign):
    """Walk raw ``mf.diff`` text, return changed lines with whitespace preserved.

    ``sign`` is ``"+"`` for added lines, ``"-"`` for deleted, ``"both"`` for
    both. Diff metadata lines (``+++ ---`` etc.) are skipped. CR characters
    are removed so the trailing-WS check is not fooled by CRLF endings.
    """
    out = []
    for mf in java_mods:
        diff = mf.diff or ""
        if not diff:
            continue
        for line in diff.split("\n"):
            if not line:
                continue
            if line.startswith(("+++", "---", "@@", "diff --git", "index ",
                                "new file mode", "deleted file mode",
                                "old mode", "new mode", "similarity index",
                                "rename from", "rename to", "copy from",
                                "copy to", "Binary files")):
                continue
            if sign == "+" and line.startswith("+"):
                content = line[1:]
            elif sign == "-" and line.startswith("-"):
                content = line[1:]
            elif sign == "both" and (line.startswith("+") or line.startswith("-")):
                content = line[1:]
            else:
                continue
            if content.endswith("\r"):
                content = content[:-1]
            out.append(content)
    return out


# Hunk-level metrics

def _hunks_mean(java_mods, **_):
    hunks = _get_hunks_per_file(java_mods)
    return float(np.mean(hunks)) if hunks else 0.0


def _hunks_std(java_mods, **_):
    hunks = _get_hunks_per_file(java_mods)
    return float(np.std(hunks, ddof=0)) if len(hunks) > 1 else 0.0


def _hunks_max(java_mods, **_):
    hunks = _get_hunks_per_file(java_mods)
    return float(max(hunks)) if hunks else 0.0


def _hunks_min(java_mods, **_):
    hunks = _get_hunks_per_file(java_mods)
    return float(min(hunks)) if hunks else 0.0


def _hunk_length_max(java_mods, **_):
    lengths = _get_hunk_lengths(java_mods)
    return float(max(lengths)) if lengths else 0.0


def _hunk_length_min(java_mods, **_):
    lengths = _get_hunk_lengths(java_mods)
    return float(min(lengths)) if lengths else 0.0


def _hunk_length_mean(java_mods, **_):
    lengths = _get_hunk_lengths(java_mods)
    return float(np.mean(lengths)) if lengths else 0.0


def _hunk_length_std(java_mods, **_):
    lengths = _get_hunk_lengths(java_mods)
    return float(np.std(lengths, ddof=0)) if len(lengths) > 1 else 0.0


def _avg_hunk_per_file_with_sign(java_mods, sign):
    """Average number of hunks containing at least one line of ``sign`` per file.

    ``sign`` is ``"+"`` or ``"-"``.
    """
    if not java_mods:
        return 0.0
    prefix_skip = "+++" if sign == "+" else "---"
    counts = []
    for mf in java_mods:
        diff = mf.diff or ""
        n = sum(
            1 for m in _RE_HUNK_BODY.finditer(diff)
            if any(
                l.startswith(sign) and not l.startswith(prefix_skip)
                for l in m.group(1).split("\n")
            )
        )
        counts.append(n)
    return float(np.mean(counts)) if counts else 0.0


def _avg_hunk_per_file_la(java_mods, **_):
    return _avg_hunk_per_file_with_sign(java_mods, "+")


def _avg_hunk_per_file_ld(java_mods, **_):
    return _avg_hunk_per_file_with_sign(java_mods, "-")


def _avg_hunk_per_file_all(java_mods, **_):
    """Average hunk count per file (all hunks regardless of direction)."""
    return _hunks_mean(java_mods)


# TrailingWhiteSpace (needs raw diff text)

def _trailing_ws_la(java_mods, **_):
    raw = _strip_comment_only_lines(_changed_lines_from_raw_diff(java_mods, "+"))
    return _trailing_ws_ratio(raw)


def _trailing_ws_ld(java_mods, **_):
    raw = _strip_comment_only_lines(_changed_lines_from_raw_diff(java_mods, "-"))
    return _trailing_ws_ratio(raw)


def _trailing_ws_all(java_mods, **_):
    raw = _strip_comment_only_lines(_changed_lines_from_raw_diff(java_mods, "both"))
    return _trailing_ws_ratio(raw)


# Section 3 — INLINE_FAMILY_REGISTRY (data-driven dispatch)
#
# Each row: (primitive, bare_aliases, scoped_base, uses_comments)
#
#   primitive       : a callable from Section 1
#   bare_aliases    : list of metric names that map to (primitive, "LA", uses_comments)
#                     (the bare name has no scope suffix; defaults to added lines)
#   scoped_base     : if not None, generates "{base}_LA", "{base}_LD", "{base}_ALL"
#                     entries that map to (primitive, "<scope>", uses_comments)
#   uses_comments   : when True the primitive is called on the RAW added lines
#                     (with comments preserved); otherwise on the comment-stripped
#                     version. Routes to ``ctx.line_set(scope, code_only=not uses_c)``.

_INLINE_FAMILY_REGISTRY = [
    # Line-length family
    (_avg_line_length_from,    ["avgLineLength"],                         "AvgLineLength",   False),
    (_std_line_length_from,    ["stdDevLineLength"],                      "StdLineLength",   False),
    (_max_line_length_from,    ["maxLineLength"],                         "MaxLineLength",   False),
    (_min_line_length_from,    ["minLineLength"],                         "MinLineLength",   False),

    # Tabs / spaces
    (_tabs_density_from,       ["TabsDensity"],                            "TabDensity",      False),
    (_avg_tabs_from,           [],                                         "AvgTabCount",     False),
    (_std_tabs_from,           [],                                         "StdTabCount",     False),
    (_max_tabs_from,           ["MaxTabs"],                                "MaxTabCount",     False),
    (_min_tabs_from,           ["MinTabs"],                                "MinTabCount",     False),
    (_spaces_density_from,     ["SpacesDensity"],                          "SpaceDensity",    False),
    (_avg_spaces_from,         [],                                         "AvgSpaceCount",   False),
    (_std_spaces_from,         [],                                         "StdSpaceCount",   False),
    (_max_spaces_from,         ["MaxSpaces"],                              "MaxSpaceCount",   False),
    (_min_spaces_from,         ["MinSpaces"],                              "MinSpaceCount",   False),

    # Empty lines / whitespace
    (_empty_lines_density_from, ["EmptyLinesDensity"],                     "EmptyLineDensity", False),
    (_max_empty_lines_consecutive_from, [],                                "MaxConsecutiveEmptyLines", False),
    (_white_space_ratio_from,   ["whiteSpaceRatio"],                       "WhitespaceToNonWhitespaceRatio", False),
    (_avg_whitespaces_from,     [],                                        "AvgWhitespaceChars", False),
    (_std_whitespaces_from,     [],                                        "StdWhitespaceChars", False),
    (_max_whitespaces_from,     ["MaxWhiteSpaces"],                        "MaxWhitespaceChars", False),
    (_min_whitespaces_from,     ["MinWhiteSpaces"],                        "MinWhitespaceChars", False),

    # Comments (uses_comments=True — keep raw, unstripped lines)
    (_comment_density_chars_from,    ["CommentDensityChars"],              "CommentCharDensity",   True),
    (_comment_density_words_from,    ["CommentDensityWords"],              "CommentWordDensity",   True),
    (_avg_comment_length_from,       ["AvgCommentLength"],                 "AvgCommentLength",     True),
    (_std_comment_length_from,       ["StdCommentLength"],                 "StdCommentLength",     True),
    (_max_comment_length_from,       ["MaxCommentLength"],                 "MaxCommentLength",     True),
    (_min_comment_length_from,       ["MinCommentLength"],                 "MinCommentLength",     True),
    (_avg_comment_length_line_from,    ["AvgCommentLength_line"],          "AvgLineCommentLength",    True),
    (_std_comment_length_line_from,    [],                                 "StdLineCommentLength",    True),
    (_max_comment_length_line_from,    [],                                 "MaxLineCommentLength",    True),
    (_min_comment_length_line_from,    [],                                 "MinLineCommentLength",    True),
    (_avg_comment_length_block_from,   ["AvgCommentLength_block"],         "AvgBlockCommentLength",   True),
    (_std_comment_length_block_from,   [],                                 "StdBlockCommentLength",   True),
    (_max_comment_length_block_from,   [],                                 "MaxBlockCommentLength",   True),
    (_min_comment_length_block_from,   [],                                 "MinBlockCommentLength",   True),
    (_avg_comment_length_javadoc_from, ["AvgCommentLength_javadoc"],       "AvgJavadocCommentLength", True),
    (_std_comment_length_javadoc_from, [],                                 "StdJavadocCommentLength", True),
    (_max_comment_length_javadoc_from, [],                                 "MaxJavadocCommentLength", True),
    (_min_comment_length_javadoc_from, [],                                 "MinJavadocCommentLength", True),
    (_inline_comment_density_from,  [],                                    "LineCommentCharShare",    True),
    (_block_comment_density_from,   [],                                    "BlockCommentCharShare",   True),
    (_javadoc_comment_density_from, [],                                    "JavadocCommentCharShare", True),

    # Brace placement / parenthesis spacing
    (_new_line_before_open_brace_from, ["newLineBeforeOpenBrace"],         "NewLineBeforeOpenBraceRatio", False),
    (_space_before_paren_ratio,        [],                                 "SpaceBeforeParenthesisRatio", False),
]

# Scoped alias base names accepted for explicit requests.
_INLINE_SCOPED_ALIASES = {
    "maxLineLength": "MaxLineLength",
    "minLineLength": "MinLineLength",
    "TabsDensity": "TabDensity",
    "MaxTabs": "MaxTabCount",
    "MinTabs": "MinTabCount",
    "SpacesDensity": "SpaceDensity",
    "MaxSpaces": "MaxSpaceCount",
    "MinSpaces": "MinSpaceCount",
    "EmptyLinesDensity": "EmptyLineDensity",
    "MaxEmptyLinesConsecutives": "MaxConsecutiveEmptyLines",
    "WhitespacesRatio": "WhitespaceToNonWhitespaceRatio",
    "MaxWhiteSpaces": "MaxWhitespaceChars",
    "MinWhiteSpaces": "MinWhitespaceChars",
    "CommentDensityChars": "CommentCharDensity",
    "CommentDensityWords": "CommentWordDensity",
    "AvgCommentLength_line": "AvgLineCommentLength",
    "AvgCommentLength_block": "AvgBlockCommentLength",
    "AvgCommentLength_javadoc": "AvgJavadocCommentLength",
    "InlineCommentDensity": "LineCommentCharShare",
    "BlockCommentDensity": "BlockCommentCharShare",
    "JavadocCommentDensity": "JavadocCommentCharShare",
    "newLineBeforeOpenBrace": "NewLineBeforeOpenBraceRatio",
    "SpaceBeforeParenthesis": "SpaceBeforeParenthesisRatio",
}


def _build_inline_dispatch():
    """Expand the family registry into the flat ``metric_name -> (prim, scope, uses_c)`` dict."""
    out = {}
    for prim, bares, base, uses_c in _INLINE_FAMILY_REGISTRY:
        for alias in bares:
            out[alias] = (prim, "LA", uses_c)
        if base:
            out[base] = (prim, "ALL", uses_c)
            for scope in ("LA", "LD", "ALL"):
                out[f"{base}_{scope}"] = (prim, scope, uses_c)
    for alias_base, canonical_base in _INLINE_SCOPED_ALIASES.items():
        out[alias_base] = out[canonical_base]
        for scope in ("LA", "LD", "ALL"):
            out[f"{alias_base}_{scope}"] = out[f"{canonical_base}_{scope}"]
    return out


# Flat dispatch table: metric_name -> (primitive, scope, uses_comments)
INLINE_DISPATCH = _build_inline_dispatch()


# Section 4 — Java-mods handlers (specials)
#
# Each value is a callable taking ``java_mods`` (the rest of ``ctx`` is
# ignored). The handler returns the metric value directly.

_JAVA_MODS_HANDLERS = {
    # Hunk metrics. Bare means all hunks; `_LA`/`_LD` restrict to hunks
    # containing added/deleted lines.
    "AvgHunksPerFile":      _avg_hunk_per_file_all,
    "AvgHunksPerFile_LA":   _avg_hunk_per_file_la,
    "AvgHunksPerFile_LD":   _avg_hunk_per_file_ld,
    "AvgHunksPerFile_ALL":  _avg_hunk_per_file_all,
    "StdHunksPerFile":      _hunks_std,
    "MaxHunksPerFile":      _hunks_max,
    "MinHunksPerFile":      _hunks_min,
    "AvgHunkLength":        _hunk_length_mean,
    "StdHunkLength":        _hunk_length_std,
    "MaxHunkLength":        _hunk_length_max,
    "MinHunkLength":        _hunk_length_min,
    "AvgHunkPerFile_LA":    _avg_hunk_per_file_la,
    "AvgHunkPerFile_LD":    _avg_hunk_per_file_ld,
    "AvgHunkPerFile_ALL":   _avg_hunk_per_file_all,
    "StdHunkPerFile":       _hunks_std,
    "maxHunkLength":        _hunk_length_max,
    "minHunkLength":        _hunk_length_min,
    "maxHunksPerFile":      _hunks_max,
    "minHunksPerFile":      _hunks_min,

    # TrailingWhiteSpace (raw unified diff)
    "TrailingWhitespaceRatio":     _trailing_ws_all,
    "TrailingWhitespaceRatio_LA":  _trailing_ws_la,
    "TrailingWhitespaceRatio_LD":  _trailing_ws_ld,
    "TrailingWhitespaceRatio_ALL": _trailing_ws_all,
    "TrailingWhiteSpace_LA":  _trailing_ws_la,
    "TrailingWhiteSpace_LD":  _trailing_ws_ld,
    "TrailingWhiteSpace_ALL": _trailing_ws_all,
}


# Section 5 — Entry point

def compute_stylometry_inline(ctx: CommitContext, metric_name: str) -> float:
    """Return the value of a single inline stylometry metric for one commit.

    Routes on metric name:

    1. If in ``_JAVA_MODS_HANDLERS`` (hunks, trailing-WS) → call the special
       handler with ``ctx.java_mods``.
    2. Otherwise look up ``INLINE_DISPATCH[metric_name]`` for the
       ``(primitive, scope, uses_comments)`` triple and invoke the primitive
       on ``ctx.line_set(scope, code_only=not uses_comments)``.

    Parameters
    ----------
    ctx : CommitContext
        Per-commit container. Reads ``ctx.java_mods`` (specials) and
        ``ctx.line_set(scope, code_only)`` (family-dispatch).
    metric_name : str
        Name of the metric to compute.

    Returns
    -------
    float
        Computed metric value.

    Raises
    ------
    KeyError
        If the metric name is not registered in either dispatch table.
    """
    java_mods_handler = _JAVA_MODS_HANDLERS.get(metric_name)
    if java_mods_handler is not None:
        return java_mods_handler(ctx.java_mods)

    primitive, scope, uses_comments = INLINE_DISPATCH[metric_name]
    lines = ctx.line_set(scope, code_only=not uses_comments)
    return primitive(lines)
