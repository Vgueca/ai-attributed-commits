#!/usr/bin/env python3
"""Measure error handling and synchronisation in a Java file.

Count try, throw, assert and synchronized statements, plus the types
listed in throws clauses. Divide by the statement count, excluding
catch clauses and blocks that wrap methods, constructors or lambdas.
Several declared exceptions can raise the ratio above one. The result
is zero when the file contains no counted statements.
"""

import logging

import numpy as np

try:
    from utils.ts_java import (
        parse as _ts_parse,
        walk,
        method_body_block_ids,
        STATEMENT_NODES,
        SECURITY_STATEMENT_NODES,
    )
    _TS_AVAILABLE = True
except Exception:  # pragma: no cover
    _TS_AVAILABLE = False


logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("SecurityPatterns")


def _calculate_security_ratio(code: str) -> float:
    """Compute the security-statement ratio for ``code``.

    Returns 0.0 for empty code or files with no Statement nodes
    (interface-only, annotation-only). Returns NaN only on catastrophic
    parse failure or when tree-sitter is unavailable.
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

    body_blocks = method_body_block_ids(tree.root_node)

    total = 0
    security = 0
    for n in walk(tree.root_node):
        if n.type in STATEMENT_NODES:
            # A method / constructor / lambda body is wrapped in a `block`
            # node in tree-sitter, but semantically the body itself is
            # not a statement (only its contents are). Exclude those
            # wrapping blocks from the denominator.
            if not (n.type == "block" and n.id in body_blocks):
                total += 1
        if n.type in SECURITY_STATEMENT_NODES:
            security += 1
        if n.type in ("method_declaration", "constructor_declaration"):
            for i in range(n.child_count):
                ch = n.child(i)
                if ch.type == "throws":
                    security += sum(
                        1 for j in range(ch.child_count)
                        if ch.child(j).type == "type_identifier"
                    )
    return float(security / total) if total > 0 else 0.0
