#!/usr/bin/env python3
"""
AvgNestingDepth.py
------------------
Average nesting depth of control-flow nodes in a Java source file.

For every nesting node in the AST (if, for, while, do, switch,
switch-expression, try, try-with-resources, catch, synchronized,
enhanced-for), record the depth at which it appears, then return the
mean. Companion to ``nestingDepth`` (the max variant) — both share
the ``NESTING_NODES`` constant in ``utils.ts_java``.

Intuition: ``nestingDepth`` captures worst-case nesting; this metric
captures the typical depth. The ratio ``AvgNestingDepth / nestingDepth``
indicates how uniform the nesting profile is (≈1 = consistently nested;
low = one deep outlier among shallow nesting).

The orchestrator computes the commit-level metric as a delta
(after − before) aggregated across modified Java files.
"""

import logging

import numpy as np

try:
    from utils.ts_java import parse as _ts_parse, NESTING_NODES
    _TS_AVAILABLE = True
except Exception:  # pragma: no cover
    _TS_AVAILABLE = False


logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("AvgNestingDepth")


def _calculate_avg_nesting_depth(code: str) -> float:
    """Mean nesting depth across all nesting nodes in ``code``.

    Returns 0.0 for empty code or for files with no nesting nodes.
    Returns NaN only on catastrophic parse failure or when tree-sitter
    is unavailable.
    """
    if not _TS_AVAILABLE:
        return np.nan
    if not code.strip():
        return 0.0
    try:
        tree = _ts_parse(code)
    except Exception as e:  # pragma: no cover
        logger.debug(f"tree-sitter parse failed: {e}")
        return np.nan

    depth_values = []
    stack = [(tree.root_node, 0)]
    while stack:
        n, d = stack.pop()
        nd = d + 1 if n.type in NESTING_NODES else d
        if n.type in NESTING_NODES:
            depth_values.append(nd)
        for i in range(n.child_count - 1, -1, -1):
            stack.append((n.child(i), nd))
    return float(np.mean(depth_values)) if depth_values else 0.0
