#!/usr/bin/env python3
"""
Shared identifier-splitting utility and identifier-filtering constants
used by the diff-based metric modules in the identifier family.
"""

import re
from typing import List


# Single-letter generic type parameter names that are NOT counted as real
# identifiers when computing identifier metrics. They are type placeholders
# (e.g. ``Map<K, V>``, ``List<T>``), not author-chosen names.
#
# This set is used by ``_extract_identifiers_from_lines`` (numerator),
# ``_count_javalang_tokens_from_lines`` (denominator of IdentifiersDensity),
# ``_calculate_avg_words_per_identifier_from_lines``, and the
# OverDescriptiveRatio helpers — keeping numerator and denominator
# symmetric across the whole family.
TYPE_PARAMETERS = frozenset({'T', 'E', 'K', 'V', 'R', 'U', 'S', 'N'})


def split_identifier(identifier: str) -> List[str]:
    """
    Split camelCase or snake_case identifiers into lowercase words.

    Examples:
        getUserName -> ['get', 'user', 'name']
        user_name  -> ['user', 'name']
        MAX_VALUE  -> ['max', 'value']
    """
    identifier = identifier.replace("_", " ")
    identifier = re.sub(r"([a-z])([A-Z])", r"\1 \2", identifier)
    identifier = re.sub(r"([0-9])([A-Za-z])", r"\1 \2", identifier)
    identifier = re.sub(r"([A-Za-z])([0-9])", r"\1 \2", identifier)
    parts = identifier.split()
    return [p.lower() for p in parts if p]
