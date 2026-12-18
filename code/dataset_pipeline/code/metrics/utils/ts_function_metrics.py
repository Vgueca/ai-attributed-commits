"""Read method and constructor declarations from Java fragments with Tree-sitter.

Length includes the signature and both endpoint lines. Skip methods without
a body. A compact record constructor has no explicit parameter list.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from utils.ts_java import parse, walk


# ---------------------------------------------------------------------------
# Node-set constants
# ---------------------------------------------------------------------------

# Tree-sitter node types that we treat as "a function-like declaration".
# `compact_constructor_declaration` is the inside-record `public Point { ... }`
# form (no parameter list — it implicitly takes the record components).
FUNCTION_NODE_TYPES = frozenset({
    "method_declaration",
    "constructor_declaration",
    "compact_constructor_declaration",
})

# Inside formal_parameters, these are what we count as 1 parameter each.
PARAM_NODE_TYPES = frozenset({
    "formal_parameter",
    "spread_parameter",     # varargs `T... args`
})


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FunctionInfo:
    """Attribute-accessible record matching the subset of lizard.FunctionInfo
    used by FunctionMetricsDiff.py: `name`, `length`, `parameter_count`."""
    name: str
    length: int
    parameter_count: int


def analyze_lines(lines: List[str]) -> List[FunctionInfo]:
    """Detect Java function/constructor declarations in `lines`.

    `lines` is a list of source-code strings (typically diff added/deleted
    lines). They are wrapped in a synthetic class shell and a trailing brace
    so that fragments like a diff that does NOT include the method's own
    closing `}` still parse with the function body terminated.

    Returns a list of FunctionInfo. Empty list when no functions are
    detected (matching lizard semantics).

    Time complexity: O(n) where n is the source size. Tree-sitter has no
    catastrophic backtracking — total time is bounded by the input length.
    """
    if not lines:
        return []
    code_text = "\n".join(lines)
    if not code_text.strip():
        return []

    # Same wrapping convention as the lizard-based implementation.
    # The trailing "\n}\n}" closes:
    #   * any open method body whose closing brace was NOT in the diff
    #   * the synthetic enclosing class
    # Tree-sitter is tolerant of unbalanced braces; recovery handles
    # well-formed fragments and leaves ERROR nodes for the rest.
    wrapped = "class _Diff {\n" + code_text + "\n}\n}"
    return _extract_functions(wrapped)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _extract_functions(source: str) -> List[FunctionInfo]:
    """Parse `source` and yield FunctionInfo for each function-like node."""
    tree = parse(source)
    code_bytes = source.encode("utf-8")
    out: List[FunctionInfo] = []
    for node in walk(tree.root_node):
        if node.type not in FUNCTION_NODE_TYPES:
            continue

        # Skip method declarations with no body. Tree-sitter still emits a
        # `method_declaration` node for `int foo(int x);` (interface /
        # abstract style), but lizard cannot measure its length and ignores
        # it. We mirror that behaviour to keep semantic alignment with the
        # historical implementation.
        if node.type == "method_declaration":
            body = node.child_by_field_name("body")
            if body is None:
                continue

        name = _read_name(node, code_bytes)
        length = node.end_point[0] - node.start_point[0] + 1
        parameter_count = _count_parameters(node)
        out.append(FunctionInfo(name=name, length=length,
                                parameter_count=parameter_count))
    return out


def _read_name(node, code_bytes: bytes) -> str:
    """Read the declared name for diagnostics. A missing name does not affect the measurements."""
    name_node = node.child_by_field_name("name")
    if name_node is None:
        return "?"
    return code_bytes[name_node.start_byte:name_node.end_byte].decode(
        "utf-8", errors="replace"
    )


def _count_parameters(node) -> int:
    """Count formal and vararg parameters. Return zero when no parameter list is present."""
    params = node.child_by_field_name("parameters")
    if params is None:
        return 0
    n = 0
    for i in range(params.child_count):
        ch = params.child(i)
        if ch.type in PARAM_NODE_TYPES:
            n += 1
    return n
