#!/usr/bin/env python3
"""
LiteralsDensityDiff.py
----------------------
Literals Density Metric (Diff-based)

This metric computes the literals density from added lines only (LA approach).
It uses a tokenizer to count literals in the added lines.
"""

from typing import List
import logging

try:
    import javalang
    JAVALANG_AVAILABLE = True
except ImportError:
    JAVALANG_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("LiteralsDensityDiff")


def _calculate_literals_density_from_lines(added_lines: List[str]) -> float:
    """
    Calculate literals density from added lines.
    
    Literals include: String, Integer, FloatingPoint, Boolean, Character, Null literals.
    
    Args:
        added_lines: List of code lines that were added
        
    Returns:
        Literals density (literals / total tokens)
    """
    if not JAVALANG_AVAILABLE or not added_lines:
        return 0.0
    
    # Filter out package and import lines
    filtered_lines = []
    for line in added_lines:
        stripped = line.strip()
        if stripped.startswith('package ') or stripped.startswith('import '):
            continue
        filtered_lines.append(line)
    
    if not filtered_lines:
        return 0.0
    
    code_text = "\n".join(filtered_lines)
    
    if not code_text.strip():
        return 0.0
    
    try:
        tokens = list(javalang.tokenizer.tokenize(code_text))
        if not tokens:
            return 0.0
        
        # Count literal tokens
        # Include all numeric literal types: DecimalInteger, HexInteger, BinaryInteger, OctalInteger,
        # DecimalFloatingPoint, HexFloatingPoint
        literal_count = sum(1 for tok in tokens if isinstance(tok, (
            javalang.tokenizer.String,
            javalang.tokenizer.Integer,
            javalang.tokenizer.DecimalInteger,
            javalang.tokenizer.HexInteger,
            javalang.tokenizer.BinaryInteger,
            javalang.tokenizer.OctalInteger,
            javalang.tokenizer.FloatingPoint,
            javalang.tokenizer.DecimalFloatingPoint,
            javalang.tokenizer.HexFloatingPoint,
            javalang.tokenizer.Boolean,
            javalang.tokenizer.Character,
            javalang.tokenizer.Null
        )))
        
        return literal_count / len(tokens)
        
    except javalang.tokenizer.LexerError:
        # Try line-by-line if full tokenization fails
        logger.debug("Lexer error on full text, trying line-by-line")
        all_tokens = []
        for line in filtered_lines:
            if not line.strip():
                continue
            try:
                line_tokens = list(javalang.tokenizer.tokenize(line))
                all_tokens.extend(line_tokens)
            except (javalang.tokenizer.LexerError, Exception):
                continue
        
        if not all_tokens:
            return 0.0
        
        literal_count = sum(1 for tok in all_tokens if isinstance(tok, (
            javalang.tokenizer.String,
            javalang.tokenizer.Integer,
            javalang.tokenizer.DecimalInteger,
            javalang.tokenizer.HexInteger,
            javalang.tokenizer.BinaryInteger,
            javalang.tokenizer.OctalInteger,
            javalang.tokenizer.FloatingPoint,
            javalang.tokenizer.DecimalFloatingPoint,
            javalang.tokenizer.HexFloatingPoint,
            javalang.tokenizer.Boolean,
            javalang.tokenizer.Character,
            javalang.tokenizer.Null
        )))
        
        return literal_count / len(all_tokens)
        
    except Exception as e:
        logger.debug(f"Error calculating literals density: {e}")
        return 0.0
