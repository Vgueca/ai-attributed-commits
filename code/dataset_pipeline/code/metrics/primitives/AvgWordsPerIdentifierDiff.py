#!/usr/bin/env python3
"""
AvgWordsPerIdentifierDiff.py
-----------------------------
Average Words Per Identifier Metric (Diff-based)

This metric computes the average words per identifier from added lines only (LA approach).
It uses a tokenizer to extract identifiers and splits them into words.
"""

import sys
import os
import numpy as np
from typing import List
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from utils.identifier_utils import split_identifier, TYPE_PARAMETERS

try:
    import javalang
    JAVALANG_AVAILABLE = True
except ImportError:
    JAVALANG_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("AvgWordsPerIdentifierDiff")


def _calculate_avg_words_per_identifier_from_lines(added_lines: List[str]) -> float:
    """
    Calculate average words per identifier from added lines.
    
    Args:
        added_lines: List of code lines that were added
        
    Returns:
        Average words per identifier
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
    
    # Split identifiers into words and count
    word_counts = []
    for ident in identifiers:
        words = split_identifier(ident)
        if words:
            word_counts.append(len(words))
    
    if not word_counts:
        return 0.0
    
    return float(np.mean(word_counts))
