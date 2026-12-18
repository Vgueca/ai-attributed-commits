#!/usr/bin/env python3
"""Measure operators and operands in added, deleted or combined lines.

Lowercase n1 and n2 count distinct operators and operands. Uppercase
N1 and N2 count their occurrences. Distinct string and character
literals remain separate operands.

Volume = (N1 + N2) * log2(n1 + n2)
Difficulty = (n1 / 2) * (N2 / n2)
"""
from __future__ import annotations

import math
import os
import sys
from typing import List

# `utils` lives one directory above `primitives/`
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from utils.code_tokenizer import (  # noqa: E402
    tokenize as _tokenize_categorized_raw,
    tokenize_categorized,
)


def _tokenize(lines: List[str]):
    """Return operators and operands with literal values preserved."""
    return tokenize_categorized(lines, collapse_literals=False)


def _halstead_counts(lines: List[str]):
    """Return ``(n1, n2, N1, N2)`` for the given lines."""
    if not lines:
        return 0, 0, 0, 0
    operators, operands = _tokenize(lines)
    N1 = len(operators)
    N2 = len(operands)
    n1 = len(set(operators))
    n2 = len(set(operands))
    return n1, n2, N1, N2


# ---------------------------------------------------------------------------
# Per-metric helper functions (one float each, LA / LD / ALL scopes)
# ---------------------------------------------------------------------------

def _calculate_halstead_n1_from_lines(lines: List[str]) -> float:
    """Distinct operator types (n1)."""
    n1, _, _, _ = _halstead_counts(lines)
    return float(n1)


def _calculate_halstead_n2_from_lines(lines: List[str]) -> float:
    """Distinct operand types (n2)."""
    _, n2, _, _ = _halstead_counts(lines)
    return float(n2)


def _calculate_halstead_N1_from_lines(lines: List[str]) -> float:
    """Total operator occurrences (N1)."""
    _, _, N1, _ = _halstead_counts(lines)
    return float(N1)


def _calculate_halstead_N2_from_lines(lines: List[str]) -> float:
    """Total operand occurrences (N2)."""
    _, _, _, N2 = _halstead_counts(lines)
    return float(N2)


def _calculate_halstead_volume_from_lines(lines: List[str]) -> float:
    """Halstead Volume = (N1 + N2) * log2(n1 + n2). Returns 0.0 if vocabulary is 0."""
    n1, n2, N1, N2 = _halstead_counts(lines)
    vocab = n1 + n2
    length = N1 + N2
    if vocab <= 0 or length <= 0:
        return 0.0
    return float(length * math.log2(vocab))


def _calculate_halstead_difficulty_from_lines(lines: List[str]) -> float:
    """Halstead Difficulty = (n1 / 2) * (N2 / n2). Returns 0.0 if n2 is 0."""
    n1, n2, _, N2 = _halstead_counts(lines)
    if n2 == 0:
        return 0.0
    return float((n1 / 2.0) * (N2 / n2))
