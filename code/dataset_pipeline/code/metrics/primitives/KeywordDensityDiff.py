#!/usr/bin/env python3
"""
KeywordDensityDiff.py
---------------------
Keyword Density Metric (Diff-based)

This metric computes the keyword density from added lines only (LA approach).
It uses a tokenizer to count keywords in the added lines.
"""

from typing import List
import logging

try:
    import javalang
    JAVALANG_AVAILABLE = True
except ImportError:
    JAVALANG_AVAILABLE = False

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("KeywordDensityDiff")

JAVA_KEYWORDS = {
    'abstract', 'assert', 'boolean', 'break', 'byte', 'case', 'catch', 'char',
    'class', 'const', 'continue', 'default', 'do', 'double', 'else', 'enum',
    'extends', 'final', 'finally', 'float', 'for', 'goto', 'if', 'implements',
    'import', 'instanceof', 'int', 'interface', 'long', 'native', 'new',
    'package', 'private', 'protected', 'public', 'return', 'short', 'static',
    'strictfp', 'super', 'switch', 'synchronized', 'this', 'throw', 'throws',
    'transient', 'try', 'void', 'volatile', 'while'
}


def _calculate_keyword_density_from_lines(added_lines: List[str]) -> float:
    """
    Calculate keyword density from added lines.
    
    Args:
        added_lines: List of code lines that were added
        
    Returns:
        Keyword density (keywords / total tokens)
    """
    if not JAVALANG_AVAILABLE or not added_lines:
        return 0.0

    # NOTE: import/package lines are NOT filtered here because 'import' and
    # 'package' are genuine Keyword tokens in javalang and should be counted.
    code_text = "\n".join(added_lines)

    if not code_text.strip():
        return 0.0

    try:
        tokens = list(javalang.tokenizer.tokenize(code_text))
        if not tokens:
            return 0.0
        
        keyword_count = sum(1 for tok in tokens if tok.value in JAVA_KEYWORDS)
        return keyword_count / len(tokens)

    except javalang.tokenizer.LexerError:
        # Try line-by-line if full tokenization fails
        logger.debug("Lexer error on full text, trying line-by-line")
        all_tokens = []
        for line in added_lines:
            if not line.strip():
                continue
            try:
                line_tokens = list(javalang.tokenizer.tokenize(line))
                all_tokens.extend(line_tokens)
            except (javalang.tokenizer.LexerError, Exception):
                continue

        if not all_tokens:
            return 0.0

        keyword_count = sum(1 for tok in all_tokens if tok.value in JAVA_KEYWORDS)
        return keyword_count / len(all_tokens)

    except Exception as e:
        logger.debug(f"Error calculating keyword density: {e}")
        return 0.0
