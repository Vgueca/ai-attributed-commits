"""
utils/ts_java.py
----------------
Shared tree-sitter-java parser and AST helpers used by the full-file
complexity metric primitives (nestingDepth, AvgNestingDepth,
AvgBranchingFactor, SecurityPatterns).

Properties of tree-sitter relevant to these metrics:
- Handles modern Java syntax (records, sealed classes, switch
  expressions, pattern matching, text blocks).
- Recovers from syntax errors and returns a partial AST instead of
  raising on malformed input.
- Bounded parse time (parser-grammar based, no regex backtracking).
"""
from __future__ import annotations

import tree_sitter_languages

# Single global parser instance — instantiating a Parser is non-trivial cost.
PARSER = tree_sitter_languages.get_parser("java")


# ---------------------------------------------------------------------------
# Node-set constants
# ---------------------------------------------------------------------------

# Node types whose presence increases nesting depth. Used by
# nesting_depth.py and avg_nesting_depth.py.
NESTING_NODES = frozenset({
    "if_statement",
    "for_statement", "enhanced_for_statement",
    "while_statement",
    "do_statement",
    "switch_statement", "switch_expression",
    "try_statement", "try_with_resources_statement",
    "catch_clause",
    "synchronized_statement",
})

# Statement types in the SecurityPatterns denominator. Skip catch clauses.
# The caller also skips blocks that wrap methods, constructors and lambdas.
STATEMENT_NODES = frozenset({
    "if_statement",
    "while_statement",
    "do_statement",
    "for_statement", "enhanced_for_statement",
    "assert_statement",
    "break_statement", "continue_statement", "return_statement",
    "throw_statement",
    "synchronized_statement",
    "try_statement", "try_with_resources_statement",
    "switch_expression", "switch_statement",
    "block",
    "expression_statement",
    "local_variable_declaration",
})

# Subset of STATEMENT_NODES that count as "security-related" in the
# SecurityPatterns metric numerator: error-handling and synchronization
# statements.
SECURITY_STATEMENT_NODES = frozenset({
    "try_statement", "try_with_resources_statement",
    "throw_statement",
    "assert_statement",
    "synchronized_statement",
})


# ---------------------------------------------------------------------------
# Parser front door
# ---------------------------------------------------------------------------

def parse(code: str):
    """Parse Java source. Returns the tree-sitter Tree.

    Raises only on truly catastrophic errors; ordinary syntax errors produce a
    partial AST whose root node has has_error=True.
    """
    return PARSER.parse(code.encode("utf-8"))


def walk(node):
    """Yield every node in the subtree rooted at `node` (DFS)."""
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        for i in range(n.child_count - 1, -1, -1):
            stack.append(n.child(i))


def method_body_block_ids(root):
    """Return the set of block-node ids that are method, constructor, or
    lambda bodies.

    Used by ``SecurityPatterns`` to skip these blocks when counting
    Statement nodes — a method body is structurally a block in
    tree-sitter, but semantically it should not be counted as a
    statement on its own (only its contents are statements).
    """
    out = set()
    for n in walk(root):
        if n.type in ("method_declaration", "constructor_declaration",
                      "lambda_expression"):
            for i in range(n.child_count):
                ch = n.child(i)
                if ch.type == "block":
                    out.add(ch.id)
    return out
