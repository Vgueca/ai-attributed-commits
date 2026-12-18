"""
utils/ts_complexity_metrics.py
------------------------------
Tree-sitter helpers for cyclomatic complexity.

McCabe definition used here: per method/constructor body,
  CC = 1 + count of decision points
where decision points are:
  - if_statement, while_statement, do_statement,
    for_statement, enhanced_for_statement
  - catch_clause
  - ternary_expression
  - case labels in switch / switch_expression (NOT default)
  - binary && and || operators

API:
  compute_total_cc(code)      -> float
      Sum of CC across all methods; NaN when no methods are detected.
  compute_per_method_cc(code) -> list[FunctionCC]
      Per-method CC tuples.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List

from utils.ts_java import parse, walk


# ---------------------------------------------------------------------------
# Node-set constants
# ---------------------------------------------------------------------------

FUNCTION_NODE_TYPES = frozenset({
    "method_declaration",
    "constructor_declaration",
    "compact_constructor_declaration",
})

# Decision-point node types that count for +1 CC each.
DECISION_NODE_TYPES = frozenset({
    "if_statement",
    "while_statement",
    "do_statement",
    "for_statement",
    "enhanced_for_statement",
    "catch_clause",
    "ternary_expression",
})


@dataclass(frozen=True)
class FunctionCC:
    name: str
    cyclomatic_complexity: int


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compute_total_cc(code: str) -> float:
    """Sum of cyclomatic complexity across all methods in ``code``.

    Returns 0.0 for empty code or for files with no methods
    (interface-only, abstract-only, enum-only, fields-only,
    annotation-only). A method-less file has no decision-point
    density to contribute; returning 0 keeps the per-commit aggregation
    meaningful when such a file is touched alongside method-bearing ones.
    """
    if not code or not code.strip():
        return 0.0
    fns = compute_per_method_cc(code)
    if not fns:
        return 0.0
    return float(sum(f.cyclomatic_complexity for f in fns))


def compute_per_method_cc(code: str) -> List[FunctionCC]:
    """Per-method cyclomatic complexity. Empty list when no methods found."""
    if not code or not code.strip():
        return []
    tree = parse(code)
    out: List[FunctionCC] = []
    for node in walk(tree.root_node):
        if node.type not in FUNCTION_NODE_TYPES:
            continue
        if node.type == "method_declaration":
            # Abstract/interface declaration has no body — skip.
            if node.child_by_field_name("body") is None:
                continue
        cc = 1 + _count_decisions_in_function(node)
        out.append(FunctionCC(name="?", cyclomatic_complexity=cc))
    return out


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _count_decisions_in_function(fn_node) -> int:
    """Count decision points inside a function-like node.
    Excludes nested function-like declarations; they are counted independently.
    """
    count = 0
    for n in _iter_excluding_nested_functions(fn_node):
        if n is fn_node:
            continue
        if n.type in DECISION_NODE_TYPES:
            count += 1
            continue
        if n.type == "switch_label":
            # `case X` / `case A, B` count; `default` does not.
            for c in _children(n):
                if c.type == "case":
                    count += 1
                    break
            continue
        if n.type == "binary_expression":
            # && and || each contribute +1.
            for c in _children(n):
                if c.type in ("&&", "||"):
                    count += 1
    return count


def _iter_excluding_nested_functions(root):
    """Iterative DFS over `root`'s descendants, skipping nested
    method/constructor declarations. Lambdas DO get traversed — their
    decision points count toward the enclosing method's CC.
    """
    stack = [(root, True)]
    while stack:
        node, is_root = stack.pop()
        yield node
        if not is_root and node.type in FUNCTION_NODE_TYPES:
            continue
        for i in range(node.child_count - 1, -1, -1):
            stack.append((node.child(i), False))


def _children(node):
    return [node.child(i) for i in range(node.child_count)]


# Method-name extraction is intentionally not implemented:
# FunctionCC.name is never consumed by any caller — compute_total_cc
# only reads .cyclomatic_complexity. If a future caller needs names,
# implement a `_read_name(node, code_bytes)` helper here that decodes
# node.child_by_field_name("name") from the source bytes.
