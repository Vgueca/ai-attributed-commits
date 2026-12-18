#!/usr/bin/env python3
"""Summarise function lengths and parameter counts from Java diff fragments.

The combined scope parses additions and deletions separately, then pools
the detected methods and constructors. See utils/ts_function_metrics.py.
"""

import logging
import os
import sys
from typing import List

# Ensure `utils.*` resolves when this file is loaded by the dynamic helper
# loader in handlers/complexity.py (which loads metrics/<name>.py by file
# path, bypassing the package layout).  Idempotent on re-import.
_METRICS_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _METRICS_ROOT not in sys.path:
    sys.path.insert(0, _METRICS_ROOT)

logger = logging.getLogger("FunctionMetricsDiff")

try:
    from utils.ts_function_metrics import analyze_lines as _ts_analyze_lines
    TREE_SITTER_AVAILABLE = True
except Exception as _e:
    TREE_SITTER_AVAILABLE = False
    logger.warning(
        "tree-sitter helper not available — FunctionMetricsDiff metrics "
        "will return 0.0  (cause: %s)", _e
    )

try:
    import numpy as np
    NUMPY_AVAILABLE = True
except ImportError:
    import math
    NUMPY_AVAILABLE = False


def _analyze_lines(lines: List[str]):
    """Detect Java function/constructor declarations in `lines` using tree-sitter.

    Returns a list of FunctionInfo objects (with ``.name``, ``.length``,
    ``.parameter_count``) or ``None`` when tree-sitter is unavailable.
    """
    if not TREE_SITTER_AVAILABLE or not lines:
        return None
    return _ts_analyze_lines(lines)


def _get_functions_from_lines(lines: List[str]) -> list:
    """Return the list of FunctionInfo objects detected in *lines*."""
    analysis = _analyze_lines(lines)
    if analysis is None:
        return []
    return analysis


def _calculate_avg_function_length_from_lines(lines: List[str]) -> float:
    """Average number of source lines per detected function.

    Returns 0.0 when no functions are detected or the parser is unavailable.
    This helper handles the ``_LA`` and ``_LD`` scopes (a flat snippet);
    the ``_ALL`` scope is routed to the sentinel-aware variant below.
    """
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0
    lengths = [fn.length for fn in functions]
    if NUMPY_AVAILABLE:
        return float(np.mean(lengths))
    return sum(lengths) / len(lengths)


def _calculate_std_function_length_from_lines(lines: List[str]) -> float:
    """Population standard deviation (ddof=0) of detected function lengths."""
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0
    lengths = [fn.length for fn in functions]
    if len(lengths) < 2:
        return 0.0
    if NUMPY_AVAILABLE:
        return float(np.std(lengths, ddof=0))
    mean = sum(lengths) / len(lengths)
    variance = sum((v - mean) ** 2 for v in lengths) / len(lengths)
    return math.sqrt(variance)


def _calculate_max_function_length_from_lines(lines: List[str]) -> float:
    """Maximum detected function length."""
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0
    return float(max(fn.length for fn in functions))


def _calculate_min_function_length_from_lines(lines: List[str]) -> float:
    """Minimum detected function length."""
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0
    return float(min(fn.length for fn in functions))


def _calculate_avg_params_from_lines(lines: List[str]) -> float:
    """Average parameter count per detected function.

    Returns 0.0 when no functions are detected or the parser is unavailable.
    """
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0
    params = [fn.parameter_count for fn in functions]
    if NUMPY_AVAILABLE:
        return float(np.mean(params))
    return sum(params) / len(params)


def _calculate_std_params_from_lines(lines: List[str]) -> float:
    """Population standard deviation (ddof=0) of parameter counts.

    Needs at least 2 detected functions; returns 0.0 otherwise (and also
    when the parser is unavailable).
    """
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0

    params = [fn.parameter_count for fn in functions]
    if len(params) < 2:
        return 0.0

    if NUMPY_AVAILABLE:
        return float(np.std(params, ddof=0))
    mean = sum(params) / len(params)
    variance = sum((p - mean) ** 2 for p in params) / len(params)
    return math.sqrt(variance)


def _calculate_max_params_from_lines(lines: List[str]) -> float:
    """Maximum parameter count among detected functions."""
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0
    return float(max(fn.parameter_count for fn in functions))


def _calculate_min_params_from_lines(lines: List[str]) -> float:
    """Minimum parameter count among detected functions."""
    functions = _get_functions_from_scope_lines(lines)
    if not functions:
        return 0.0
    return float(min(fn.parameter_count for fn in functions))


def _get_functions_from_scope_lines(lines: List[str]) -> list:
    """Return the detected FunctionInfo list from *lines*."""
    return _get_functions_from_lines(lines)


# ---------------------------------------------------------------------------
# _ALL scope helpers
#
# For _ALL scope, ``compute_metrics.py`` passes ``added_lines + deleted_lines``
# as a single flat list. Feeding that concatenated blob to the parser as one
# snippet can splice the closing brace of an added method with the body of a
# deleted one and inflate the detected ``length`` field. Instead we recover
# the split via a sentinel line ``__ALL_SPLIT__<n>`` (inserted by the caller)
# and analyze each half (LA, LD) independently, then combine the FunctionInfo
# lists for the aggregation.
# ---------------------------------------------------------------------------

_ALL_SPLIT_PREFIX = "__ALL_SPLIT__"


def _split_all_lines(lines: List[str]):
    """
    Split combined all_lines back into (added, deleted) halves.

    The first line of the list may be a sentinel of the form
    "__ALL_SPLIT__<n>" indicating that the first n lines (after the sentinel)
    are the added lines and the rest are deleted lines.

    If no sentinel is found, we cannot split, so return the full list for LA
    and an empty list for LD (graceful degradation).
    """
    if lines and lines[0].startswith(_ALL_SPLIT_PREFIX):
        try:
            n = int(lines[0][len(_ALL_SPLIT_PREFIX):])
            body = lines[1:]
            return body[:n], body[n:]
        except ValueError:
            pass
    return lines, []


def _calculate_avg_function_length_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: average function length across added AND deleted functions.

    Splits *lines* at the ``__ALL_SPLIT__<n>`` sentinel and analyzes each
    half independently so that the boundary does not merge two unrelated
    methods into one detected function.
    """
    la_lines, ld_lines = _split_all_lines(lines)
    la_fns = _get_functions_from_lines(la_lines)
    ld_fns = _get_functions_from_lines(ld_lines)
    all_fns = la_fns + ld_fns
    if not all_fns:
        return 0.0
    lengths = [fn.length for fn in all_fns]
    if NUMPY_AVAILABLE:
        return float(np.mean(lengths))
    return sum(lengths) / len(lengths)


def _calculate_std_function_length_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: population std (ddof=0) of added and deleted function lengths."""
    la_lines, ld_lines = _split_all_lines(lines)
    all_fns = _get_functions_from_lines(la_lines) + _get_functions_from_lines(ld_lines)
    if not all_fns:
        return 0.0
    lengths = [fn.length for fn in all_fns]
    if len(lengths) < 2:
        return 0.0
    if NUMPY_AVAILABLE:
        return float(np.std(lengths, ddof=0))
    mean = sum(lengths) / len(lengths)
    variance = sum((v - mean) ** 2 for v in lengths) / len(lengths)
    return math.sqrt(variance)


def _calculate_max_function_length_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: maximum function length across added and deleted functions."""
    la_lines, ld_lines = _split_all_lines(lines)
    all_fns = _get_functions_from_lines(la_lines) + _get_functions_from_lines(ld_lines)
    if not all_fns:
        return 0.0
    return float(max(fn.length for fn in all_fns))


def _calculate_min_function_length_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: minimum function length across added and deleted functions."""
    la_lines, ld_lines = _split_all_lines(lines)
    all_fns = _get_functions_from_lines(la_lines) + _get_functions_from_lines(ld_lines)
    if not all_fns:
        return 0.0
    return float(min(fn.length for fn in all_fns))


def _calculate_avg_params_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: average parameter count across added AND deleted functions.

    See ``_calculate_avg_function_length_all_from_lines`` for the split
    convention.
    """
    la_lines, ld_lines = _split_all_lines(lines)
    la_fns = _get_functions_from_lines(la_lines)
    ld_fns = _get_functions_from_lines(ld_lines)
    all_fns = la_fns + ld_fns
    if not all_fns:
        return 0.0
    params = [fn.parameter_count for fn in all_fns]
    if NUMPY_AVAILABLE:
        return float(np.mean(params))
    return sum(params) / len(params)


def _calculate_std_params_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: population std (ddof=0) of parameter counts across
    added AND deleted functions.

    See ``_calculate_avg_function_length_all_from_lines`` for the split
    convention.
    """
    la_lines, ld_lines = _split_all_lines(lines)
    la_fns = _get_functions_from_lines(la_lines)
    ld_fns = _get_functions_from_lines(ld_lines)
    all_fns = la_fns + ld_fns
    if not all_fns:
        return 0.0
    params = [fn.parameter_count for fn in all_fns]
    if len(params) < 2:
        return 0.0
    if NUMPY_AVAILABLE:
        return float(np.std(params, ddof=0))
    mean = sum(params) / len(params)
    variance = sum((p - mean) ** 2 for p in params) / len(params)
    return math.sqrt(variance)


def _calculate_max_params_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: maximum parameter count across added and deleted functions."""
    la_lines, ld_lines = _split_all_lines(lines)
    all_fns = _get_functions_from_lines(la_lines) + _get_functions_from_lines(ld_lines)
    if not all_fns:
        return 0.0
    return float(max(fn.parameter_count for fn in all_fns))


def _calculate_min_params_all_from_lines(lines: List[str]) -> float:
    """_ALL variant: minimum parameter count across added and deleted functions."""
    la_lines, ld_lines = _split_all_lines(lines)
    all_fns = _get_functions_from_lines(la_lines) + _get_functions_from_lines(ld_lines)
    if not all_fns:
        return 0.0
    return float(min(fn.parameter_count for fn in all_fns))
