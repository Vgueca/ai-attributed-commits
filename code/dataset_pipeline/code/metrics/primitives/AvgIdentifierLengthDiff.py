#!/usr/bin/env python3
"""
AvgIdentifierLengthDiff.py
---------------------------
Average Identifier Length Metric (Diff-based)

This metric computes the average identifier length from added lines only.
It uses a lexer to tokenize the added lines and extracts identifiers.
"""

import os
import sys
from typing import List
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from utils.identifier_utils import TYPE_PARAMETERS  # noqa: E402

try:
    import javalang
    JAVALANG_AVAILABLE = True
except ImportError:
    JAVALANG_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("AvgIdentifierLengthDiff")


def _count_javalang_tokens_from_lines(lines: List[str]) -> int:
    """Count javalang tokens in ``lines``, applying the same filters as
    ``_extract_identifiers_from_lines``: skip ``package`` / ``import``
    declarations, and exclude single-letter generic-type-parameter
    Identifier tokens (``T``, ``E``, ``K``, ``V``, ``R``, ``U``, ``S``,
    ``N``).

    Used as the denominator of ``IdentifiersDensity``. Numerator and
    denominator must share the same filtering policy so the ratio stays
    bounded and symmetric — counting K/V as tokens but not as identifiers
    would artificially deflate the density on generic-heavy code.

    Returns 0 when javalang is unavailable, when the input is empty
    after filtering, or when tokenisation fails. The caller is expected
    to guard against a zero denominator.
    """
    if not JAVALANG_AVAILABLE or not lines:
        return 0
    filtered = [
        l for l in lines
        if not l.strip().startswith(('package ', 'import '))
    ]
    if not filtered:
        return 0
    code_text = "\n".join(filtered)
    if not code_text.strip():
        return 0
    # Must match the numerator filter in `_extract_identifiers_from_lines`
    # (see utils.identifier_utils.TYPE_PARAMETERS).
    try:
        return sum(
            1 for tok in javalang.tokenizer.tokenize(code_text)
            if not (
                isinstance(tok, javalang.tokenizer.Identifier)
                and tok.value in TYPE_PARAMETERS
            )
        )
    except Exception:
        return 0


def _extract_identifiers_from_lines(added_lines: List[str]) -> List[str]:
    """
    Extract identifiers from added lines using javalang tokenizer.
    
    Strategy:
    - Filter out package and import declarations before tokenization
    - Count all identifiers found in the code (variables, methods, classes, types, etc.)
    - Optionally filter single-letter generic type parameters (T, E, K, V, etc.)
    
    Args:
        added_lines: List of code lines (strings) that were added
        
    Returns:
        List of identifier strings found in the added lines
    """
    if not JAVALANG_AVAILABLE or not added_lines:
        return []

    # Generic type parameters (T, E, K, V, R, U, S, N) are excluded from
    # the identifier list — they are type placeholders, not author-chosen
    # names. See utils.identifier_utils.TYPE_PARAMETERS for the shared set.

    # Filter out package and import lines before tokenization
    filtered_lines = []
    for line in added_lines:
        stripped = line.strip()
        # Skip package declarations and imports - these contain package names we don't want to count
        if stripped.startswith('package ') or stripped.startswith('import '):
            continue
        filtered_lines.append(line)
    
    if not filtered_lines:
        return []
    
    identifiers = []
    
    # Join lines into a single string for tokenization
    code_text = "\n".join(filtered_lines)
    
    if not code_text.strip():
        return []
    
    try:
        # Tokenize the code
        tokens = list(javalang.tokenizer.tokenize(code_text))
        
        # Extract all identifiers (IDENTIFIER tokens)
        for token in tokens:
            if isinstance(token, javalang.tokenizer.Identifier):
                ident = token.value
                
                # Skip single-letter generic type parameters
                if ident in TYPE_PARAMETERS:
                    continue
                
                identifiers.append(ident)
        
    except javalang.tokenizer.LexerError as e:
        # If tokenization fails (e.g., incomplete code), try line-by-line approach
        logger.debug(f"Lexer error on full text, trying line-by-line: {e}")
        for line in filtered_lines:
            if not line.strip():
                continue
            try:
                line_tokens = list(javalang.tokenizer.tokenize(line))
                for token in line_tokens:
                    if isinstance(token, javalang.tokenizer.Identifier):
                        ident = token.value
                        
                        # Apply same generic-type-parameter filter
                        if ident in TYPE_PARAMETERS:
                            continue
                        
                        identifiers.append(ident)
            except (javalang.tokenizer.LexerError, Exception):
                # Skip lines that can't be tokenized (e.g., incomplete statements)
                continue
    except Exception as e:
        logger.debug(f"Error extracting identifiers: {e}")
        return []
    
    return identifiers
