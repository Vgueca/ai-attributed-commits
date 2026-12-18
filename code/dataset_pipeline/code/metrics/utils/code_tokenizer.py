#!/usr/bin/env python3
"""Tokenize changed Java lines for Halstead and n-gram metrics.

Operators include punctuation, symbols and the keywords in KEYWORD_OPERATORS.
Other identifiers, type names, constants and literal values are operands.
Halstead measures retain literal values. For n-grams, string and character
literals each have a placeholder. Numeric literals keep their spelling.
"""
from __future__ import annotations

import re
from typing import List, Tuple

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

# Symbolic-operator regex. Multi-character alternatives MUST come before
# their single-character prefixes (regex alternation picks the first match
# at each position). Order: 4-char → 3-char → 2-char → 1-char.
OPERATOR_RE = re.compile(
    r'('
    r'>>>=|'
    r'>>>|<<=|>>=|\.\.\.|'
    r'\+\+|--|==|!=|<=|>=|&&|\|\||<<|>>|'
    r'\+=|-=|\*=|/=|%=|\^=|\|=|&=|'
    r'->|::|'
    r'[+\-*/%<>!=&|^~?:(){}\[\],;.@]'
    r')'
)

IDENTIFIER_RE = re.compile(r'\b[A-Za-z_$][A-Za-z0-9_$]*\b')

NUMBER_RE = re.compile(
    r'\b(?:0[xX][0-9A-Fa-f]+[lL]?'                          # hex
    r'|0[bB][01]+[lL]?'                                      # binary
    r'|[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?[fFdDlL]?'     # decimal / float
    r')\b'
)

STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"')
CHAR_RE   = re.compile(r"'(?:[^'\\]|\\.)'")

# Type names and constants such as int, String and true remain operands.
KEYWORD_OPERATORS = frozenset({
    # Control flow
    "if", "else", "for", "while", "do", "switch", "case", "default",
    "return", "break", "continue",
    "throw", "throws", "try", "catch", "finally",
    "new", "instanceof", "assert",
    "yield",
    # Modifiers
    "public", "private", "protected",
    "static", "final", "abstract",
    "synchronized", "volatile", "transient", "native", "strictfp",
    "sealed", "permits",
    # Structural type declarations
    "class", "interface", "enum", "record",
    "extends", "implements",
    "package", "import",
})

# Placeholder tokens emitted in collapsed-literal mode.
STRING_PLACEHOLDER = '"STR"'
CHAR_PLACEHOLDER   = "'C'"


def _blank_run(m: "re.Match[str]") -> str:
    """Replace a matched span with whitespace of the same length so that
    later regex passes do not match anything inside it while the byte
    offsets of subsequent tokens are preserved."""
    return " " * (m.end() - m.start())


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def tokenize(
    lines: List[str],
    *,
    collapse_literals: bool = False,
) -> List[Tuple[str, str]]:
    """Return (kind, value) pairs in source order.

    After removing line and single-line block comments, match literals,
    identifiers and operators in that order. Blank each match with spaces
    to preserve offsets and avoid counting the same text twice.
    """
    out: List[Tuple[str, str]] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue

        # Strip comments first
        text = re.sub(r'/\*.*?\*/', '', stripped)
        text = re.sub(r'//.*', '', text)

        matches: List[Tuple[int, str, str]] = []  # (pos, kind, value)

        # 1) string literals → operand
        for m in STRING_RE.finditer(text):
            value = STRING_PLACEHOLDER if collapse_literals else m.group()
            matches.append((m.start(), "opnd", value))
        text = STRING_RE.sub(_blank_run, text)

        # 2) char literals → operand
        for m in CHAR_RE.finditer(text):
            value = CHAR_PLACEHOLDER if collapse_literals else m.group()
            matches.append((m.start(), "opnd", value))
        text = CHAR_RE.sub(_blank_run, text)

        # 3) numeric literals → operand
        for m in NUMBER_RE.finditer(text):
            matches.append((m.start(), "opnd", m.group()))
        text = NUMBER_RE.sub(_blank_run, text)

        # 4) identifiers → operand OR keyword-operator
        for m in IDENTIFIER_RE.finditer(text):
            word = m.group()
            kind = "op" if word in KEYWORD_OPERATORS else "opnd"
            matches.append((m.start(), kind, word))
        text = IDENTIFIER_RE.sub(_blank_run, text)

        # 5) symbolic operators
        for m in OPERATOR_RE.finditer(text):
            matches.append((m.start(), "op", m.group()))

        # Preserve source order
        matches.sort(key=lambda t: t[0])
        out.extend((kind, value) for _, kind, value in matches)

    return out


def tokenize_linear(
    lines: List[str],
    *,
    collapse_literals: bool = False,
) -> List[str]:
    """Return token *values* (no kind tags) in source order.

    Used by the n-gram family, which treats the stream as a flat sequence
    of symbols and does not care about the operator/operand distinction.
    """
    return [value for _, value in tokenize(lines, collapse_literals=collapse_literals)]


def tokenize_categorized(
    lines: List[str],
    *,
    collapse_literals: bool = False,
) -> Tuple[List[str], List[str]]:
    """Return ``(operators, operands)`` lists.

    Used by Halstead, which accumulates counts per category and does not
    need source order. Order *within* each list is the source order of
    the tokens of that category, but the two lists are independent.
    """
    operators: List[str] = []
    operands: List[str] = []
    for kind, value in tokenize(lines, collapse_literals=collapse_literals):
        if kind == "op":
            operators.append(value)
        else:
            operands.append(value)
    return operators, operands
