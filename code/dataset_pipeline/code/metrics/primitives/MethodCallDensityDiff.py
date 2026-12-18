#!/usr/bin/env python3
"""
MethodCallDensityDiff.py
------------------------
Method call frequency metrics (diff-based). The module hosts two families
that share the same call-detection logic but normalise differently:

  - ``MethodCallRate``         : calls / non-empty lines (rate, unbounded)
  - ``MethodCallDensityTokens``: calls / total javalang tokens (density [0, 1])

The file name still ends in ``Density`` for historical reasons (renaming
the module would force a rename of every registry reference); the metric
column names ``MethodCallRate_*`` reflect what each variant actually
measures.

Both families detect calls by tokenising with javalang and matching
``identifier '('`` patterns, skipping declarations and primitive casts.
"""

from typing import List
import logging

try:
    import javalang
    JAVALANG_AVAILABLE = True
except ImportError:
    JAVALANG_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("MethodCallDensityDiff")


def _calculate_method_call_rate_from_lines(added_lines: List[str]) -> float:
    """
    Method call rate: calls / non-empty lines.

    Detects calls by looking for an identifier followed by ``(``. The result
    is a rate, not a proportion — values above 1.0 are valid (multiple calls
    per line). For a [0, 1]-bounded variant use ``MethodCallDensityTokens``.

    Args:
        added_lines: List of code lines that were added

    Returns:
        Method call rate (method calls / non-empty lines)
    """
    if not JAVALANG_AVAILABLE or not added_lines:
        return 0.0
    
    # Filter out package and import lines
    filtered_lines = []
    for line in added_lines:
        stripped = line.strip()
        if stripped.startswith('package ') or stripped.startswith('import '):
            continue
        if stripped:  # Only count non-empty lines
            filtered_lines.append(line)
    
    if not filtered_lines:
        return 0.0
    
    code_text = "\n".join(filtered_lines)
    
    if not code_text.strip():
        return 0.0
    
    # Keywords that indicate method declaration (not call)
    METHOD_DECLARATION_KEYWORDS = {
        'public', 'private', 'protected', 'static', 'final', 'abstract',
        'synchronized', 'native', 'strictfp', 'default'
    }
    
    # Type keywords that can appear before method name in declaration
    TYPE_KEYWORDS = {
        'void', 'int', 'boolean', 'byte', 'short', 'long', 'float', 'double', 'char'
    }
    
    try:
        tokens = list(javalang.tokenizer.tokenize(code_text))
        if not tokens:
            return 0.0
        
        # Count method calls by looking for Identifier followed by '('
        # Exclude: method declarations, casts, type references, and constructors
        method_call_count = 0
        
        for i in range(len(tokens) - 1):
            if isinstance(tokens[i], javalang.tokenizer.Identifier):
                # Check if next token is '('
                if not (i + 1 < len(tokens) and isinstance(tokens[i + 1], javalang.tokenizer.Separator) and tokens[i + 1].value == '('):
                    continue
                
                ident_name = tokens[i].value
                
                # Rule 0: If immediately preceded by 'new', it's a constructor - SKIP
                # Example: new StringBuilder() - this is ClassCreator, not MethodInvocation
                if i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Keyword) and tokens[i - 1].value == 'new':
                    # Constructor call - DON'T COUNT (not a MethodInvocation in javalang AST)
                    continue
                
                # Rule 1: If immediately preceded by ')', it's a method call after a cast - COUNT IT
                # Example: (float) calculateAvg()
                if i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Separator) and tokens[i - 1].value == ')':
                    method_call_count += 1
                    continue
                
                # Rule 2: If immediately preceded by '.', it's a method invocation - COUNT IT
                # Example: obj.method()
                if i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Separator) and tokens[i - 1].value == '.':
                    method_call_count += 1
                    continue
                
                # Rule 3: Check for method declaration pattern
                # Pattern: <modifier> <type> methodName() or just <type> methodName()
                # Key: if immediately before is a type/keyword AND there's no '=' between, it's declaration
                is_declaration = False
                has_assignment_or_call_context = False
                
                # Check immediately previous token
                if i >= 1:
                    prev_token = tokens[i - 1]
                    
                    # If prev is a type or modifier keyword, likely declaration
                    if isinstance(prev_token, (javalang.tokenizer.Keyword, javalang.tokenizer.BasicType)):
                        # Check if there's an '=' or other call indicators in the lookback
                        for j in range(max(0, i - 6), i):
                            if isinstance(tokens[j], javalang.tokenizer.Operator) and tokens[j].value == '=':
                                has_assignment_or_call_context = True
                                break
                            if isinstance(tokens[j], javalang.tokenizer.Keyword) and tokens[j].value in METHOD_DECLARATION_KEYWORDS:
                                is_declaration = True
                                break
                        
                        # If no assignment found and prev is type, it's a declaration
                        if not has_assignment_or_call_context:
                            is_declaration = True
                    
                    # If prev is an Identifier (could be return type in declaration)
                    elif isinstance(prev_token, javalang.tokenizer.Identifier):
                        # Check for declaration pattern: <modifier> <Type> methodName(
                        # Look back one more to see if there's a modifier
                        if i >= 2:
                            prev_prev = tokens[i - 2]
                            if isinstance(prev_prev, javalang.tokenizer.Keyword) and prev_prev.value in METHOD_DECLARATION_KEYWORDS:
                                is_declaration = True
                
                # Rule 4: If we're at the start or after a statement separator, check carefully
                # Example: "process(data);" - no type before, it's a call
                if i == 0 or (i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Separator) and tokens[i - 1].value == ';'):
                    # Standalone call, COUNT IT
                    method_call_count += 1
                    continue
                
                # Final decision
                if not is_declaration:
                    method_call_count += 1
        
        num_lines = len(filtered_lines)
        return method_call_count / num_lines if num_lines > 0 else 0.0
        
    except javalang.tokenizer.LexerError:
        # Try line-by-line if full tokenization fails
        logger.debug("Lexer error on full text, trying line-by-line")
        method_call_count = 0
        valid_lines = 0
        
        for line in filtered_lines:
            if not line.strip():
                continue
            valid_lines += 1
            try:
                line_tokens = list(javalang.tokenizer.tokenize(line))
                for i in range(len(line_tokens) - 1):
                    if isinstance(line_tokens[i], javalang.tokenizer.Identifier):
                        if i + 1 < len(line_tokens) and isinstance(line_tokens[i + 1], javalang.tokenizer.Separator) and line_tokens[i + 1].value == '(':
                            # Apply same declaration filtering logic
                            is_declaration = False
                            has_assignment = False
                            
                            for j in range(max(0, i - 5), i):
                                if isinstance(line_tokens[j], javalang.tokenizer.Operator) and line_tokens[j].value == '=':
                                    has_assignment = True
                                    break
                                if isinstance(line_tokens[j], javalang.tokenizer.Keyword):
                                    if line_tokens[j].value in METHOD_DECLARATION_KEYWORDS:
                                        is_declaration = True
                                        break
                            
                            if has_assignment:
                                is_declaration = False
                            
                            if not has_assignment and i >= 1:
                                prev_token = line_tokens[i - 1]
                                if isinstance(prev_token, (javalang.tokenizer.Keyword, javalang.tokenizer.BasicType, javalang.tokenizer.Identifier)):
                                    is_declaration = True
                                    for j in range(max(0, i - 5), i):
                                        if isinstance(line_tokens[j], javalang.tokenizer.Operator) and line_tokens[j].value == '=':
                                            is_declaration = False
                                            break
                            
                            if not is_declaration:
                                method_call_count += 1
            except (javalang.tokenizer.LexerError, Exception):
                continue
        
        return method_call_count / valid_lines if valid_lines > 0 else 0.0
        
    except Exception as e:
        logger.debug(f"Error calculating method call density: {e}")
        return 0.0


def _calculate_method_call_density_tokens_from_lines(added_lines: List[str]) -> float:
    """
    Calculate method call density from added lines using total tokens as denominator.

    Same method-call detection logic as _calculate_method_call_density_from_lines,
    but returns  method_calls / total_tokens  instead of  method_calls / non_empty_lines,
    making it directly comparable to KeywordDensity and LiteralsDensity.

    Args:
        added_lines: List of code lines that were added

    Returns:
        Method call density (method calls / total tokens)
    """
    if not JAVALANG_AVAILABLE or not added_lines:
        return 0.0

    # Filter out package and import lines
    filtered_lines = []
    for line in added_lines:
        stripped = line.strip()
        if stripped.startswith('package ') or stripped.startswith('import '):
            continue
        if stripped:
            filtered_lines.append(line)

    if not filtered_lines:
        return 0.0

    code_text = "\n".join(filtered_lines)

    if not code_text.strip():
        return 0.0

    METHOD_DECLARATION_KEYWORDS = {
        'public', 'private', 'protected', 'static', 'final', 'abstract',
        'synchronized', 'native', 'strictfp', 'default'
    }
    TYPE_KEYWORDS = {
        'void', 'int', 'boolean', 'byte', 'short', 'long', 'float', 'double', 'char'
    }

    try:
        tokens = list(javalang.tokenizer.tokenize(code_text))
        if not tokens:
            return 0.0

        method_call_count = 0
        for i in range(len(tokens) - 1):
            if isinstance(tokens[i], javalang.tokenizer.Identifier):
                if not (i + 1 < len(tokens) and isinstance(tokens[i + 1], javalang.tokenizer.Separator) and tokens[i + 1].value == '('):
                    continue
                if i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Keyword) and tokens[i - 1].value == 'new':
                    continue
                if i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Separator) and tokens[i - 1].value == ')':
                    method_call_count += 1
                    continue
                if i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Separator) and tokens[i - 1].value == '.':
                    method_call_count += 1
                    continue
                is_declaration = False
                has_assignment_or_call_context = False
                if i >= 1:
                    prev_token = tokens[i - 1]
                    if isinstance(prev_token, (javalang.tokenizer.Keyword, javalang.tokenizer.BasicType)):
                        for j in range(max(0, i - 6), i):
                            if isinstance(tokens[j], javalang.tokenizer.Operator) and tokens[j].value == '=':
                                has_assignment_or_call_context = True
                                break
                            if isinstance(tokens[j], javalang.tokenizer.Keyword) and tokens[j].value in METHOD_DECLARATION_KEYWORDS:
                                is_declaration = True
                                break
                        if not has_assignment_or_call_context:
                            is_declaration = True
                    elif isinstance(prev_token, javalang.tokenizer.Identifier):
                        if i >= 2:
                            prev_prev = tokens[i - 2]
                            if isinstance(prev_prev, javalang.tokenizer.Keyword) and prev_prev.value in METHOD_DECLARATION_KEYWORDS:
                                is_declaration = True
                if i == 0 or (i >= 1 and isinstance(tokens[i - 1], javalang.tokenizer.Separator) and tokens[i - 1].value == ';'):
                    method_call_count += 1
                    continue
                if not is_declaration:
                    method_call_count += 1

        # Denominator: total tokens (consistent with KeywordDensity / LiteralsDensity)
        return method_call_count / len(tokens) if tokens else 0.0

    except javalang.tokenizer.LexerError:
        logger.debug("Lexer error on full text, trying line-by-line")
        method_call_count = 0
        all_tokens = []
        for line in filtered_lines:
            if not line.strip():
                continue
            try:
                line_tokens = list(javalang.tokenizer.tokenize(line))
                all_tokens.extend(line_tokens)
                for i in range(len(line_tokens) - 1):
                    if isinstance(line_tokens[i], javalang.tokenizer.Identifier):
                        if i + 1 < len(line_tokens) and isinstance(line_tokens[i + 1], javalang.tokenizer.Separator) and line_tokens[i + 1].value == '(':
                            is_declaration = False
                            has_assignment = False
                            for j in range(max(0, i - 5), i):
                                if isinstance(line_tokens[j], javalang.tokenizer.Operator) and line_tokens[j].value == '=':
                                    has_assignment = True
                                    break
                                if isinstance(line_tokens[j], javalang.tokenizer.Keyword):
                                    if line_tokens[j].value in METHOD_DECLARATION_KEYWORDS:
                                        is_declaration = True
                                        break
                            if has_assignment:
                                is_declaration = False
                            if not has_assignment and i >= 1:
                                prev_token = line_tokens[i - 1]
                                if isinstance(prev_token, (javalang.tokenizer.Keyword, javalang.tokenizer.BasicType, javalang.tokenizer.Identifier)):
                                    is_declaration = True
                                    for j in range(max(0, i - 5), i):
                                        if isinstance(line_tokens[j], javalang.tokenizer.Operator) and line_tokens[j].value == '=':
                                            is_declaration = False
                                            break
                            if not is_declaration:
                                method_call_count += 1
            except (javalang.tokenizer.LexerError, Exception):
                continue

        return method_call_count / len(all_tokens) if all_tokens else 0.0

    except Exception as e:
        logger.debug(f"Error calculating method call density (tokens): {e}")
        return 0.0
