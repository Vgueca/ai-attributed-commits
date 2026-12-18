#!/usr/bin/env python3
"""
nestingDepth.py
---------------
Maximum nesting depth of control-flow nodes in a Java source file.

A "nesting node" is one of: if, for, enhanced-for, while, do, switch,
switch-expression, try, try-with-resources, catch, synchronized.
The metric is the deepest stack of such nodes anywhere in the file —
i.e. the worst-case nesting, not the average (see avg_nesting_depth.py
for the mean variant).

The orchestrator computes the commit-level metric as a delta
(after − before) aggregated across modified Java files.
"""

import logging

import numpy as np

try:
    from utils.ts_java import parse as _ts_parse, NESTING_NODES
    _TS_AVAILABLE = True
except Exception:  # pragma: no cover - import guard
    _TS_AVAILABLE = False


logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("nestingDepth")


def _calculate_nesting_depth(code: str) -> float:
    """Maximum nesting depth in ``code``.

    Returns 0.0 for empty code or for files with no nesting nodes
    (a flat file has no nesting to count). Returns NaN only on
    catastrophic parse failure or when tree-sitter is unavailable.
    """
    if not _TS_AVAILABLE:
        return np.nan
    if not code.strip():
        return 0.0
    try:
        tree = _ts_parse(code)
    except Exception as e:  # pragma: no cover - tree-sitter rarely raises
        logger.debug(f"tree-sitter parse failed: {e}")
        return np.nan

    max_depth = 0
    # Iterative DFS, carrying nesting depth so far.
    stack = [(tree.root_node, 0)]
    while stack:
        n, d = stack.pop()
        nd = d + 1 if n.type in NESTING_NODES else d
        if n.type in NESTING_NODES and nd > max_depth:
            max_depth = nd
        for i in range(n.child_count - 1, -1, -1):
            stack.append((n.child(i), nd))
    return float(max_depth)
