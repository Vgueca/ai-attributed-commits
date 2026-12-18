#!/usr/bin/env python3
"""
NamingConventionDiff.py
------------------------
Naming-convention ratios computed over identifier tokens in diff lines.

Metrics:
  - camelCaseRatio_LA/_LD/_ALL     : fraction of identifiers that are camelCase
  - snakeCaseRatio_LA/_LD/_ALL     : fraction of identifiers that contain '_'
  - endsWithDigitsRatio_LA/_LD/_ALL: fraction of identifiers that end with digits

Identifier extraction delegates to _extract_identifiers_from_lines in
AvgIdentifierLengthDiff.py (same logic as AvgIdentifierLength* metrics).

Definitions:
  camelCase  : starts with a lowercase letter AND contains at least one
               uppercase letter somewhere after the first character.
               e.g. "getUserById" ✓, "CONSTANT" ✗, "snake_case" ✗
  snake_case : contains at least one underscore ('_').
               e.g. "my_var" ✓, "MY_CONST" ✓, "camelCase" ✗
  endsWithDigits: last character(s) are digits.
               e.g. "retry3" ✓, "page10" ✓, "retry" ✗

All ratios are in [0.0, 1.0]; returns 0.0 when no identifiers are found.
"""

import logging
import re
import sys
import os
from typing import List

logger = logging.getLogger("NamingConventionDiff")

# Import identifier extractor from sibling module
sys.path.insert(0, os.path.dirname(__file__))
try:
    from AvgIdentifierLengthDiff import _extract_identifiers_from_lines
    _EXTRACTOR_AVAILABLE = True
except ImportError:
    _EXTRACTOR_AVAILABLE = False
    logger.warning("AvgIdentifierLengthDiff not found — NamingConventionDiff metrics will return 0.0")
    def _extract_identifiers_from_lines(lines: List[str]) -> List[str]:  # noqa: F811
        return []

_CAMEL_CASE_RE = re.compile(r"^[a-z]\w*[A-Z]\w*$")
_HAS_UNDERSCORE_RE = re.compile(r"_")
_ENDS_DIGITS_RE = re.compile(r"\d+$")


def _calculate_camel_case_ratio_from_lines(lines: List[str]) -> float:
    """
    Fraction of identifiers that follow camelCase convention.

    camelCase: starts with a lowercase letter AND has ≥1 uppercase letter
    after the first character AND contains no underscores.
    SCREAMING_SNAKE, snake_case, and PascalCase are excluded.
    """
    identifiers = _extract_identifiers_from_lines(lines)
    if not identifiers:
        return 0.0

    camel = sum(
        1 for ident in identifiers
        if _CAMEL_CASE_RE.match(ident) and not _HAS_UNDERSCORE_RE.search(ident)
    )
    return camel / len(identifiers)


def _calculate_snake_case_ratio_from_lines(lines: List[str]) -> float:
    """
    Fraction of identifiers that contain at least one underscore.

    This captures both snake_case and SCREAMING_SNAKE_CASE conventions.
    """
    identifiers = _extract_identifiers_from_lines(lines)
    if not identifiers:
        return 0.0
    snake = sum(1 for ident in identifiers if "_" in ident)
    return snake / len(identifiers)


def _calculate_ends_with_digits_ratio_from_lines(lines: List[str]) -> float:
    """
    Fraction of identifiers whose last character(s) form a numeric suffix.

    e.g. "retry3", "attempt10", "node2" all match; "retry", "mp3Player" do not.
    """
    identifiers = _extract_identifiers_from_lines(lines)
    if not identifiers:
        return 0.0
    ends_digit = sum(1 for ident in identifiers if _ENDS_DIGITS_RE.search(ident))
    return ends_digit / len(identifiers)
