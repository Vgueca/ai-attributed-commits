"""Conceptual family lookup for canonical metric names.

The metric registry is the source of truth for emitted names. This module adds
the manuscript-facing family layer used by package documentation, tests, and
external inspection tools. It does not control dispatch: implementation files
may still route metrics by computation path.
"""
from __future__ import annotations

try:
    from .registry import (
        ALL_METRICS_LIST,
        CODE_COMPLEXITY_ALIAS_METRICS,
        CODE_COMPLEXITY_METRICS,
        COMMENTS_FORMATTING_LAYOUT_ALIAS_METRICS,
        HISTORY_EXPERIENCE_ALIAS_METRICS,
        HISTORY_EXPERIENCE_METRICS,
        LEXICAL_STYLE_ALIAS_METRICS,
        LEXICAL_STYLE_CANONICAL,
        SIZE_DIFFUSION_ALIAS_METRICS,
        SIZE_DIFFUSION_METRICS,
    )
except ImportError:  # pragma: no cover - direct script/import compatibility
    from registry import (  # type: ignore
        ALL_METRICS_LIST,
        CODE_COMPLEXITY_ALIAS_METRICS,
        CODE_COMPLEXITY_METRICS,
        COMMENTS_FORMATTING_LAYOUT_ALIAS_METRICS,
        HISTORY_EXPERIENCE_ALIAS_METRICS,
        HISTORY_EXPERIENCE_METRICS,
        LEXICAL_STYLE_ALIAS_METRICS,
        LEXICAL_STYLE_CANONICAL,
        SIZE_DIFFUSION_ALIAS_METRICS,
        SIZE_DIFFUSION_METRICS,
    )


CATEGORIES = (
    "size_diffusion",
    "history_experience",
    "code_complexity",
    "lexical_style",
    "comments_formatting_layout",
)

_LEXICAL_STYLE_METRICS = set(LEXICAL_STYLE_CANONICAL)

_COMMENTS_FORMATTING_LAYOUT_METRICS = (
    set(ALL_METRICS_LIST)
    - set(SIZE_DIFFUSION_METRICS)
    - set(HISTORY_EXPERIENCE_METRICS)
    - set(CODE_COMPLEXITY_METRICS)
    - _LEXICAL_STYLE_METRICS
)

_COMMENTS_EXTRA_ALIASES = {
    "avgLineLength",
    "stdDevLineLength",
    "whiteSpaceRatio",
    "AvgIdentifierLengthDiff",
    "AvgWordsPerIdentifierDiff",
    "OverDescriptiveRatioDiff",
}


def category(metric_name: str) -> str:
    """Return the manuscript-facing family for ``metric_name``.

    Canonical names are classified exactly. Supported alias names are accepted
    for compatibility with explicit metric requests and old CSV migration
    tools. Unknown names fall back to `comments_formatting_layout`, the least
    risky raw-line family for external inspection.
    """
    if metric_name in SIZE_DIFFUSION_METRICS or metric_name in SIZE_DIFFUSION_ALIAS_METRICS:
        return "size_diffusion"
    if metric_name in HISTORY_EXPERIENCE_METRICS or metric_name in HISTORY_EXPERIENCE_ALIAS_METRICS:
        return "history_experience"
    if metric_name in CODE_COMPLEXITY_METRICS or metric_name in CODE_COMPLEXITY_ALIAS_METRICS:
        return "code_complexity"
    if metric_name in _LEXICAL_STYLE_METRICS or metric_name in LEXICAL_STYLE_ALIAS_METRICS:
        return "lexical_style"
    if (
        metric_name in _COMMENTS_FORMATTING_LAYOUT_METRICS
        or metric_name in COMMENTS_FORMATTING_LAYOUT_ALIAS_METRICS
        or metric_name in _COMMENTS_EXTRA_ALIASES
    ):
        return "comments_formatting_layout"
    return "comments_formatting_layout"


def metrics_in(cat: str) -> set[str]:
    """Return canonical metrics belonging to ``cat``."""
    if cat not in CATEGORIES:
        raise ValueError(f"Unknown category: {cat!r}. Valid categories: {CATEGORIES}")
    return {m for m in ALL_METRICS_LIST if category(m) == cat}


def category_counts() -> dict[str, int]:
    """Return canonical metric counts by manuscript-facing family."""
    counts = {c: 0 for c in CATEGORIES}
    for metric in ALL_METRICS_LIST:
        counts[category(metric)] += 1
    return counts


__all__ = ["CATEGORIES", "category", "metrics_in", "category_counts"]
