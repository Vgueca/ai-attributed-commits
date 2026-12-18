#!/usr/bin/env python3
"""
StatementMetricsDiff.py
------------------------
Declaration-density metrics derived from diff lines.

Metrics:
  - numDeclarationsDensity_LA/_LD/_ALL      : declaration count / total tokens
  - numDeclarationsDensityLines_LA/_LD/_ALL : declaration count / non-empty lines

A "declaration" is detected by locating Identifier tokens and checking whether
the preceding token is any Identifier (custom type, any case) or a known
primitive/keyword type.  This covers well-known types (int, String, List, ...)
and arbitrary user-defined types (MyClass, myClass, ...), while excluding
assignments to already-declared variables and method declarations.

Tokenization uses javalang; falls back to line-by-line on LexerError.
"""

import logging
from typing import List

logger = logging.getLogger("StatementMetricsDiff")

try:
    import javalang
    JAVALANG_AVAILABLE = True
except ImportError:
    JAVALANG_AVAILABLE = False
    logger.warning("javalang not available — StatementMetricsDiff metrics will return 0.0")

# Keyword tokens that act as types in declarations (primitives + common stdlib)
_KNOWN_TYPE_KEYWORDS = {
    "int", "double", "float", "long", "char", "byte", "short", "boolean",
    "var",
    "String", "Integer", "Double", "Float", "Long", "Character", "Byte",
    "Short", "Boolean",
    "Object", "Number",
    "List", "Map", "Set", "Queue", "Deque", "Stack",
    "ArrayList", "LinkedList", "HashMap", "TreeMap", "HashSet", "TreeSet",
    "Optional", "Stream",
}


def _tokenize(lines: List[str]):
    """
    Tokenize *lines* with javalang.  Returns list of tokens, or [] on failure.

    Strategy: try the full joined text first; fall back to line-by-line on
    LexerError so that partial/incomplete Java code is still usable.
    """
    if not JAVALANG_AVAILABLE or not lines:
        return []

    code_text = "\n".join(lines)
    if not code_text.strip():
        return []

    try:
        return list(javalang.tokenizer.tokenize(code_text))
    except javalang.tokenizer.LexerError:
        all_tokens = []
        for line in lines:
            if not line.strip():
                continue
            try:
                all_tokens.extend(javalang.tokenizer.tokenize(line))
            except Exception:
                continue
        return all_tokens
    except Exception as e:
        logger.debug(f"Tokenisation error: {e}")
        return []


def _tokenize_flat(lines: List[str]):
    """
    Tokenize *lines* and strip generic-type-parameter content — every token
    that sits strictly inside matching ``<...>`` brackets, plus the brackets
    themselves.

    The numerator (declaration count) and the denominator (token count) of
    ``numDeclarationsDensity`` both consume this flat stream so the ratio
    stays internally consistent; counting ``<String>`` as part of "size"
    while excluding it from "declaration-events" would inflate the
    denominator on generic-heavy code.
    """
    if not JAVALANG_AVAILABLE:
        return []
    tokens = _tokenize(lines)
    if not tokens:
        return []
    Operator = javalang.tokenizer.Operator
    flat = []
    depth = 0
    for tok in tokens:
        if isinstance(tok, Operator) and tok.value == "<":
            depth += 1
        elif isinstance(tok, Operator) and tok.value == ">":
            if depth > 0:
                depth -= 1
        elif depth == 0:
            flat.append(tok)
    return flat


def _count_declarations(lines: List[str]) -> int:
    """
    Count variable/field declarations in *lines*.

    Strategy: collapse the token stream by removing generic type parameters
    (everything between matching '<' and '>') to produce a flat sequence, then
    scan that flat sequence with a simple state machine:

      state=NORMAL  → when we see a type token, move to state=AFTER_TYPE
      state=AFTER_TYPE → when we see an Identifier NOT followed by '(', count it
                         as a declaration; on ',' stay in AFTER_TYPE (multi-decl);
                         on ';'/'{'/'}' or other non-comma non-identifier reset.

    Handles:
      - Primitive types:       int x = 1;
      - Stdlib types:          String s = "foo";   List<X> items;
      - Custom types:          MyClass obj = ...;  myClass obj;
      - Generic custom types:  Map<String, Integer> map = ...;
      - Multiple decls:        int a, b, c;   double x = 1, y = 2;

    Excludes:
      - Simple assignments:    x = 5          (no type context)
      - Method calls/decls:    foo(x) / void foo() {   (Identifier followed by '(')
    """
    flat = _tokenize_flat(lines)
    if not flat:
        return 0

    Identifier = javalang.tokenizer.Identifier
    Keyword = javalang.tokenizer.Keyword
    Separator = javalang.tokenizer.Separator
    Operator = javalang.tokenizer.Operator

    # ── State-machine scan ────────────────────────────────────────────────────
    def is_type(t):
        return isinstance(t, Identifier) or (
            isinstance(t, Keyword) and t.value in _KNOWN_TYPE_KEYWORDS
        )

    def is_comma(t):
        return (isinstance(t, Operator) and t.value == ",") or \
               (isinstance(t, Separator) and t.value == ",")

    def is_reset(t):
        return isinstance(t, Separator) and t.value in {";", "{", "}"}

    # States:
    #   0 = NORMAL (no active type)
    #   1 = AFTER_TYPE (just saw a type token, expecting variable name)
    #   2 = IN_INIT (counting initialization tokens after '='; reset on ',' or ';')
    NORMAL, AFTER_TYPE, IN_INIT = 0, 1, 2
    count = 0
    state = NORMAL
    init_depth = 0  # tracks '(' nesting inside initializer
    n = len(flat)

    for i, tok in enumerate(flat):
        if is_reset(tok):
            state = NORMAL
            init_depth = 0
            continue

        if state == NORMAL:
            if is_type(tok):
                state = AFTER_TYPE

        elif state == AFTER_TYPE:
            if isinstance(tok, Identifier):
                nxt = flat[i + 1] if i + 1 < n else None
                if nxt is not None and isinstance(nxt, Separator) and nxt.value == "(":
                    # Method declaration/call — not a variable
                    state = NORMAL
                else:
                    count += 1
                    # Decide next state based on what follows the variable name:
                    #   '='  → initializer expression coming  → IN_INIT
                    #   ','  → next variable name coming      → AFTER_TYPE
                    #   ';'  → handled by is_reset            → will reset
                    #   else → conservatively reset
                    if nxt is not None and isinstance(nxt, Operator) and nxt.value == "=":
                        state = IN_INIT
                    elif nxt is not None and is_comma(nxt):
                        state = AFTER_TYPE
                    else:
                        state = NORMAL
            elif is_comma(tok):
                pass  # stay in AFTER_TYPE (e.g. int a, b — comma before next name)
            elif is_type(tok):
                pass  # another type token — stay
            else:
                state = NORMAL

        elif state == IN_INIT:
            # Inside an initializer expression — wait for ',' at depth=0
            if isinstance(tok, Separator) and tok.value == "(":
                init_depth += 1
            elif isinstance(tok, Separator) and tok.value == ")":
                init_depth -= 1
            elif is_comma(tok) and init_depth == 0:
                # Comma at top level ends this initializer → next var name coming
                state = AFTER_TYPE
            # ';' is handled by is_reset above

    return count


def _calculate_num_declarations_density_from_lines(lines: List[str]) -> float:
    """
    Declaration density (tokens denominator) =
        number of declarations / total tokens.

    The denominator uses the *flat* token stream (with ``<...>`` and the
    angle brackets themselves removed) so it shares the same filtering
    policy as the numerator. Returns 0.0 when the line list is empty or
    produces no tokens.
    """
    flat = _tokenize_flat(lines)
    if not flat:
        return 0.0
    return _count_declarations(lines) / len(flat)


def _calculate_num_declarations_density_lines_from_lines(lines: List[str]) -> float:
    """
    Declaration density (lines denominator) =
        number of declarations / number of non-empty lines.

    Returns 0.0 when there are no non-empty lines.
    """
    non_empty = [l for l in lines if l.strip()]
    if not non_empty:
        return 0.0
    return _count_declarations(lines) / len(non_empty)