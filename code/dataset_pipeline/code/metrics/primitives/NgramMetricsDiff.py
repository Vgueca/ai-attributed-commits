#!/usr/bin/env python3
"""Count individual tokens and adjacent pairs or triples in changed lines.

The tokenizer uses placeholders for strings and characters while preserving
their positions. Uniqueness divides the number of distinct sequences by the
total number of sequences. Entropy uses base-2 logarithms and returns zero
when the input is too short to form a sequence.
"""
from __future__ import annotations

import math
import os
import sys
from collections import Counter
from typing import List

# `utils` lives one directory above `primitives/`
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from utils.code_tokenizer import tokenize_linear  # noqa: E402


def _tokenize_to_list(lines: List[str]) -> List[str]:
    """Return a flat ordered list of tokens for *lines*.

    Strings and chars are collapsed to ``"STR"`` / ``'C'`` placeholders;
    every other token category (identifiers, numbers, operators,
    punctuation, keyword-operators) is emitted with its surface form.
    """
    return tokenize_linear(lines, collapse_literals=True)


# ---------------------------------------------------------------------------
# Entropy helper
# ---------------------------------------------------------------------------

def _entropy(counter: Counter, total: int) -> float:
    """Shannon entropy (bits) over the multinomial defined by *counter*."""
    if total <= 0:
        return 0.0
    return float(-sum((c / total) * math.log2(c / total) for c in counter.values()))


# ---------------------------------------------------------------------------
# Unigram helpers
# ---------------------------------------------------------------------------

def _calculate_unigram_vocab_size_from_lines(lines: List[str]) -> float:
    """Number of distinct token types (vocabulary richness)."""
    tokens = _tokenize_to_list(lines)
    return float(len(set(tokens))) if tokens else 0.0


def _calculate_unigram_density_from_lines(lines: List[str]) -> float:
    """Type-token ratio: distinct tokens / total tokens. Returns 0.0 for
    empty input."""
    tokens = _tokenize_to_list(lines)
    if not tokens:
        return 0.0
    return float(len(set(tokens)) / len(tokens))


def _calculate_unigram_repetition_from_lines(lines: List[str]) -> float:
    """Repetition rate: ``1 - UnigramDensity`` when there are tokens, 0.0
    otherwise. The empty-input case returns 0.0 (not 1.0) so that the
    "no signal" baseline is identical across vocab / density /
    repetition."""
    tokens = _tokenize_to_list(lines)
    if not tokens:
        return 0.0
    return 1.0 - len(set(tokens)) / len(tokens)


# ---------------------------------------------------------------------------
# Bigram helpers
# ---------------------------------------------------------------------------

def _bigrams(tokens: List[str]):
    return list(zip(tokens, tokens[1:]))


def _calculate_bigram_entropy_from_lines(lines: List[str]) -> float:
    """Shannon entropy (bits) of the bigram distribution."""
    tokens = _tokenize_to_list(lines)
    if len(tokens) < 2:
        return 0.0
    bg = _bigrams(tokens)
    counter = Counter(bg)
    return _entropy(counter, len(bg))


def _calculate_bigram_uniqueness_from_lines(lines: List[str]) -> float:
    """Distinct bigrams / total bigrams."""
    tokens = _tokenize_to_list(lines)
    if len(tokens) < 2:
        return 0.0
    bg = _bigrams(tokens)
    return float(len(set(bg)) / len(bg))


# ---------------------------------------------------------------------------
# Trigram helpers
# ---------------------------------------------------------------------------

def _trigrams(tokens: List[str]):
    return list(zip(tokens, tokens[1:], tokens[2:]))


def _calculate_trigram_entropy_from_lines(lines: List[str]) -> float:
    """Shannon entropy (bits) of the trigram distribution."""
    tokens = _tokenize_to_list(lines)
    if len(tokens) < 3:
        return 0.0
    tg = _trigrams(tokens)
    counter = Counter(tg)
    return _entropy(counter, len(tg))


def _calculate_trigram_uniqueness_from_lines(lines: List[str]) -> float:
    """Distinct trigrams / total trigrams."""
    tokens = _tokenize_to_list(lines)
    if len(tokens) < 3:
        return 0.0
    tg = _trigrams(tokens)
    return float(len(set(tg)) / len(tg))
