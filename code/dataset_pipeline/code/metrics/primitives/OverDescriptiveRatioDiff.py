#!/usr/bin/env python3
"""
OverDescriptiveRatioDiff.py
----------------------------
Over Descriptive Ratio Metric (Diff-based)

This metric computes the over descriptive ratio from added lines only (LA approach).
It uses a tokenizer to extract identifiers and calculates the ratio of identifiers
with more than 3 words.
"""

import os
import sys
from typing import List
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from utils.identifier_utils import split_identifier, TYPE_PARAMETERS  # noqa: E402

try:
    import javalang
    JAVALANG_AVAILABLE = True
except ImportError:
    JAVALANG_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("OverDescriptiveRatioDiff")


def _calculate_over_descriptive_ratio_from_lines(added_lines: List[str]) -> float:
    """
    Calculate over descriptive ratio from added lines.
    
    Over-descriptive is defined as identifiers with more than 3 words.
    
    Args:
        added_lines: List of code lines that were added
        
    Returns:
        Over descriptive ratio (identifiers with >3 words / total identifiers)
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
    
    identifiers = []
    
    try:
        tokens = list(javalang.tokenizer.tokenize(code_text))
        
        # Extract all identifiers
        for token in tokens:
            if isinstance(token, javalang.tokenizer.Identifier):
                ident = token.value
                
                # Skip single-letter generic type parameters
                if ident in TYPE_PARAMETERS:
                    continue
                
                identifiers.append(ident)
        
    except javalang.tokenizer.LexerError:
        # Try line-by-line if full tokenization fails
        logger.debug("Lexer error on full text, trying line-by-line")
        for line in filtered_lines:
            if not line.strip():
                continue
            try:
                line_tokens = list(javalang.tokenizer.tokenize(line))
                for token in line_tokens:
                    if isinstance(token, javalang.tokenizer.Identifier):
                        ident = token.value
                        if ident in TYPE_PARAMETERS:
                            continue
                        identifiers.append(ident)
            except (javalang.tokenizer.LexerError, Exception):
                continue
    except Exception as e:
        logger.debug(f"Error extracting identifiers: {e}")
        return 0.0
    
    if not identifiers:
        return 0.0
    
    # Split identifiers into words and count those with >3 words
    word_counts = []
    for ident in identifiers:
        words = split_identifier(ident)
        if words:
            word_counts.append(len(words))
    
    if not word_counts:
        return 0.0
    
    # Count identifiers with 3 or more words (t3 threshold: >= 3)
    over_descriptive_count = sum(1 for wc in word_counts if wc >= 3)

    return float(over_descriptive_count) / len(word_counts)


def _calculate_over_descriptive_ratio_t2_from_lines(added_lines: List[str]) -> float:
    """
    Calculate over descriptive ratio (t2 variant) from added lines.

    Over-descriptive is defined as identifiers with 2 or more words (>= 2).

    Args:
        added_lines: List of code lines that were added

    Returns:
        Over descriptive ratio (identifiers with >= 2 words / total identifiers)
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

    identifiers = []

    try:
        tokens = list(javalang.tokenizer.tokenize(code_text))

        # Extract all identifiers
        for token in tokens:
            if isinstance(token, javalang.tokenizer.Identifier):
                ident = token.value

                if ident in TYPE_PARAMETERS:
                    continue

                identifiers.append(ident)

    except javalang.tokenizer.LexerError:
        logger.debug("Lexer error on full text, trying line-by-line")
        for line in filtered_lines:
            if not line.strip():
                continue
            try:
                line_tokens = list(javalang.tokenizer.tokenize(line))
                for token in line_tokens:
                    if isinstance(token, javalang.tokenizer.Identifier):
                        ident = token.value
                        if ident in TYPE_PARAMETERS:
                            continue
                        identifiers.append(ident)
            except (javalang.tokenizer.LexerError, Exception):
                continue
    except Exception as e:
        logger.debug(f"Error extracting identifiers: {e}")
        return 0.0

    if not identifiers:
        return 0.0

    # Split identifiers into words and count those with >= 2 words
    word_counts = []
    for ident in identifiers:
        words = split_identifier(ident)
        if words:
            word_counts.append(len(words))

    if not word_counts:
        return 0.0

    # Count identifiers with 2 or more words (t2 threshold: >= 2)
    over_descriptive_count = sum(1 for wc in word_counts if wc >= 2)

    return float(over_descriptive_count) / len(word_counts)
