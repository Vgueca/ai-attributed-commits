#!/usr/bin/env python3
"""
cyclomaticComplexity.py
------------------------
McCabe cyclomatic complexity, per Java source string.

Definition: for the given source, sum the McCabe cyclomatic complexity
of every detected method, constructor, and compact constructor body.
Returns 0.0 if no methods are detected (the file contributes 0
complexity, not NaN — see ``utils.ts_complexity_metrics`` for the
detailed decision-point rules).

Used by the orchestrator at the commit level under the name
``AvgCyclomaticComplexity`` (mean of per-file deltas) and via the
StdCyclomaticComplexity / MaxCC / MinCC aggregations.
"""

import logging
import os
import sys

import numpy as np

# Ensure `utils.*` resolves when this file is loaded by the dynamic helper
# loader in handlers/complexity.py (which loads metrics/<name>.py by file
# path, bypassing the package layout). Idempotent on re-import.
_METRICS_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _METRICS_ROOT not in sys.path:
    sys.path.insert(0, _METRICS_ROOT)

logger = logging.getLogger("cyclomaticComplexity")

try:
    from utils.ts_complexity_metrics import compute_total_cc as _ts_total_cc
    TREE_SITTER_AVAILABLE = True
except Exception as _e:
    TREE_SITTER_AVAILABLE = False
    logger.warning(
        "tree-sitter complexity helper not available — "
        "cyclomaticComplexity will return NaN  (cause: %s)", _e
    )


def _calculate_cyclomatic_complexity(code: str) -> float:
    """Sum of cyclomatic complexity across all methods in ``code``.

    Returns NaN only when tree-sitter itself is unavailable
    (catastrophic). For empty code or files with no methods, returns
    0.0 — method-less files (interfaces, fields-only, annotation-only)
    have no decision-point density to contribute, and returning 0
    keeps the per-commit aggregation meaningful when such a file is
    touched alongside method-bearing ones.
    """
    if not TREE_SITTER_AVAILABLE:
        return np.nan
    return _ts_total_cc(code)
