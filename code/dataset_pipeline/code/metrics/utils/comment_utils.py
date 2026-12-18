#!/usr/bin/env python3
"""
utils/comment_utils.py
----------------------
Helpers for extracting Java comments and tokenizing Java code lines.
"""
from utils.regex_utils import (
    _RE_SINGLE_LINE_COMMENT, _RE_MULTI_LINE_COMMENT,
    _RE_JAVADOC_COMMENT, _RE_BLOCK_COMMENT, _RE_LINE_COMMENT,
)


def _strip_strings_and_chars(text: str) -> str:
    """Return ``text`` with string and character literal CONTENTS replaced
    by empty placeholders (``""`` / ``''``). Comments are preserved
    verbatim so that downstream comment-extraction regexes can find them
    intact (the original character spans inside comments are unchanged).

    Used as a preprocessing step before comment extraction to avoid
    false matches like::

        int x = "// not a comment";
        int y = "/* not a block */";

    Pipeline order (single left-to-right pass):
      1. If we hit ``/*``, copy the block comment verbatim until ``*/``.
      2. If we hit ``//``, copy the line comment verbatim until ``\\n``.
      3. If we hit ``"``: emit ``""``, scan past the closing quote
         (handling ``\\"``).
      4. If we hit ``'``: emit ``''``, scan past the closing quote
         (handling ``\\'``).
      5. Otherwise copy the character.

    Text blocks (``\"\"\"...\"\"\"``) are treated conservatively: the
    triple-quote is detected and the whole block is replaced with ``""``.
    """
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        # Block comment — preserve verbatim
        if c == '/' and i + 1 < n and text[i + 1] == '*':
            j = text.find('*/', i + 2)
            if j == -1:
                out.append(text[i:])
                break
            out.append(text[i:j + 2])
            i = j + 2
            continue
        # Line comment — preserve verbatim to end of line
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            j = text.find('\n', i + 2)
            if j == -1:
                out.append(text[i:])
                break
            out.append(text[i:j])
            i = j
            continue
        # Text block (Java 15+): replace whole `"""..."""` with `""`
        if c == '"' and i + 2 < n and text[i + 1] == '"' and text[i + 2] == '"':
            j = text.find('"""', i + 3)
            out.append('""')
            i = (j + 3) if j != -1 else n
            continue
        # String literal — replace contents with `""`
        if c == '"':
            out.append('""')
            i += 1
            while i < n and text[i] != '"':
                if text[i] == '\\' and i + 1 < n:
                    i += 2
                else:
                    i += 1
            i += 1  # skip closing quote (or run off end safely)
            continue
        # Char literal — replace contents with `''`
        if c == "'":
            out.append("''")
            i += 1
            while i < n and text[i] != "'":
                if text[i] == '\\' and i + 1 < n:
                    i += 2
                else:
                    i += 1
            i += 1
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def _extract_comments(code_text: str):
    """Extract block and line comments from Java code text.

    String and char literal contents are stripped first so that markers
    appearing inside string literals (e.g. ``"// fake"``) do NOT produce
    false comment matches.

    Returns (block_comments, line_comments). ``block_comments`` includes
    javadoc-style comments (``/** ... */``). Line comments are extracted
    after removing block comments to avoid double-counting.
    """
    code_text = _strip_strings_and_chars(code_text)
    block = _RE_MULTI_LINE_COMMENT.findall(code_text)
    stripped = _RE_MULTI_LINE_COMMENT.sub("", code_text)
    lines = _RE_SINGLE_LINE_COMMENT.findall(stripped)
    return block, lines


def _extract_comments_by_type(text: str):
    """Extract javadoc, block (non-javadoc), and line comments separately.

    String and char literal contents are stripped first so that markers
    appearing inside string literals do NOT produce false comment matches.

    Returns (javadoc_list, block_list, line_list).
    """
    text = _strip_strings_and_chars(text)
    javadoc = _RE_JAVADOC_COMMENT.findall(text)
    no_javadoc = _RE_JAVADOC_COMMENT.sub("", text)
    block = _RE_BLOCK_COMMENT.findall(no_javadoc)
    no_multi = _RE_MULTI_LINE_COMMENT.sub("", text)
    line = _RE_LINE_COMMENT.findall(no_multi)
    return javadoc, block, line


def _tokenize_lines_safe(lines: list) -> list:
    """Tokenize a list of Java code lines with javalang; return token list."""
    try:
        import javalang
    except ImportError:
        return []
    filtered = [l for l in lines
                if not l.strip().startswith("package ")
                and not l.strip().startswith("import ")]
    code = "\n".join(filtered)
    try:
        return list(javalang.tokenizer.tokenize(code))
    except Exception:
        toks = []
        for l in filtered:
            try:
                toks += list(javalang.tokenizer.tokenize(l))
            except Exception:
                pass
        return toks
