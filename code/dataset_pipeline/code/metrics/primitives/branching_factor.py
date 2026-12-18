#!/usr/bin/env python3
"""
branching_factor.py
-------------------
Two related per-file primitives over the AST of a Java source file:

  ``_calculate_avg_branching_factor`` (backs the ``AvgBranchingFactor``
       per-commit column) — average named_child_count over internal AST
       nodes. This is NOT the canonical search-tree branching factor;
       it is a project-specific structural-density measure.

  ``_calculate_branching_factor`` (backs the ``BranchingFactor``
       per-commit column) — canonical Russell & Norvig (AIMA Ch. 3.4)
       definition: the maximum number of successors of any single node
       in the tree.

Both share the tree-sitter parse via ``utils.ts_java.parse``. The
orchestrator computes per-commit deltas (after − before) and aggregates
across modified Java files.
"""

import logging

import numpy as np

try:
    from utils.ts_java import parse as _ts_parse, walk
    _TS_AVAILABLE = True
except Exception:  # pragma: no cover
    _TS_AVAILABLE = False


logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("BranchingFactor")


def _calculate_avg_branching_factor(code: str) -> float:
    """Mean ``named_child_count`` over internal AST nodes of ``code``.

    Definition:

        b_avg = total_named_children_of_internal_nodes
                / count_of_internal_nodes

    An internal node is one with ``named_child_count > 0`` — pure-leaf
    nodes are excluded from the denominator. Both leaf and non-leaf
    named children count toward the numerator.

    This is the project's structural-density primitive; it is NOT the
    canonical AIMA branching factor (use ``_calculate_branching_factor``
    for that). Backs the ``AvgBranchingFactor`` column at commit level.

    Returns 0.0 for empty code or trees with no internal nodes. Returns
    NaN only on catastrophic parse failure or when tree-sitter is
    unavailable.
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

    total_internal_nodes = 0
    total_named_children = 0
    for n in walk(tree.root_node):
        if n.named_child_count == 0:
            continue
        total_internal_nodes += 1
        total_named_children += n.named_child_count
    return float(total_named_children / total_internal_nodes) if total_internal_nodes else 0.0


def _calculate_branching_factor(code: str) -> float:
    """Canonical AIMA branching factor: maximum ``named_child_count``
    over all nodes of the AST.

    Definition (Russell & Norvig, AIMA Ch. 3.4): for a tree ``T``,

        b = max(out_degree(v) for v in nodes(T))

    where ``out_degree`` is the number of successors (i.e.
    ``named_child_count`` in the tree-sitter representation). This is
    the per-file primitive backing the ``BranchingFactor`` column at
    commit level.

    Returns 0.0 for empty code (no nodes to scan). Returns NaN only on
    catastrophic parse failure or when tree-sitter is unavailable.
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

    max_fanout = 0
    for n in walk(tree.root_node):
        if n.named_child_count > max_fanout:
            max_fanout = n.named_child_count
    return float(max_fanout)
