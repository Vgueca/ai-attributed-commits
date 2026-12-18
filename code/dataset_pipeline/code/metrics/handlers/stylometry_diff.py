#!/usr/bin/env python3
"""Compute diff metrics on pooled lines or summarise the values of individual files."""
import numpy as np

from context import CommitContext
from utils.diff_utils import _get_lines_per_file

# IdentifierDensity uses the same tokenizer for identifiers and the token count.
from primitives.AvgIdentifierLengthDiff import _count_javalang_tokens_from_lines


_ALL_SPLIT_PREFIX = "__ALL_SPLIT__"


def _scoped_names(*bases):
    names = set()
    for base in bases:
        names.update({base, f"{base}_LA", f"{base}_LD", f"{base}_ALL"})
    return names


# Metrics whose helper returns List[str] of identifiers (not a float)
_IDENT_METRICS = {
    *_scoped_names(
        "AvgIdentifierLength", "StdIdentifierLength",
        "MaxIdentifierLength", "MinIdentifierLength",
        "IdentifierDensity", "AvgIdentifierDensity",
        "StdIdentifierDensity", "MaxIdentifierDensity", "MinIdentifierDensity",
    ),
    "AvgIdentifierLength_LA", "AvgIdentifierLength_LD", "AvgIdentifierLength_ALL",
    "maxIdentifierLength", "minIdentifierLength",
    "StdIdentifierLength_LA", "StdIdentifierLength_LD", "StdIdentifierLength_ALL",
    "maxIdentifierLength_LA", "maxIdentifierLength_LD", "maxIdentifierLength_ALL",
    "minIdentifierLength_LA", "minIdentifierLength_LD", "minIdentifierLength_ALL",
    "IdentifiersDensity_LA", "IdentifiersDensity_LD", "IdentifiersDensity_ALL",
    "StdIdentifiersDensity", "maxIdentifiersDensity", "minIdentifiersDensity",
    "StdIdentifiersDensity_LA", "StdIdentifiersDensity_LD", "StdIdentifiersDensity_ALL",
    "maxIdentifiersDensity_LA", "maxIdentifiersDensity_LD", "maxIdentifiersDensity_ALL",
    "minIdentifiersDensity_LA", "minIdentifiersDensity_LD", "minIdentifiersDensity_ALL",
    # Bare-name variant (added-lines scope, equivalent to _LA)
    "AvgIdentifierLengthDiff",
}

# Metrics that use AvgIdentifierLengthDiff helper and need per-file words aggregation
_WORDS_METRICS = {
    *_scoped_names(
        "AvgWordsPerIdentifier", "StdWordsPerIdentifier",
        "MaxWordsPerIdentifier", "MinWordsPerIdentifier",
    ),
    "AvgWordsPerIdentifier_LA", "AvgWordsPerIdentifier_LD", "AvgWordsPerIdentifier_ALL",
    "StdWordsPerIdentifier", "MaxWordsPerIdentifier",
    "StdWordsPerIdentifier_LA", "StdWordsPerIdentifier_LD", "StdWordsPerIdentifier_ALL",
    "MaxWordsPerIdentifier_LA", "MaxWordsPerIdentifier_LD", "MaxWordsPerIdentifier_ALL",
}

_PER_FILE_WORDS = {
    *_scoped_names(
        "StdWordsPerIdentifier", "MaxWordsPerIdentifier", "MinWordsPerIdentifier",
    ),
    "StdWordsPerIdentifier", "MaxWordsPerIdentifier",
    "StdWordsPerIdentifier_LA", "StdWordsPerIdentifier_LD", "StdWordsPerIdentifier_ALL",
    "MaxWordsPerIdentifier_LA", "MaxWordsPerIdentifier_LD", "MaxWordsPerIdentifier_ALL",
}

# Generic diff metrics that compute per-file Avg/Std/max/min aggregations.
# All four sets contain the same families × aggregation prefix combinations,
# and all operate on the per-file *added* scope (no LA/LD/ALL split for the
# aggregations themselves).
#
# Note: the bare-name commit-level density (e.g. `KeywordsDensity_LA`) is a
# token-WEIGHTED density (all files concatenated → one big tokenisation),
# while `AvgKeywordsDensity` here is the UNWEIGHTED mean of per-file values.
# The two differ on commits with heterogeneous file sizes.
_AVG_METRICS = {
    *_scoped_names(
        "AvgKeywordDensity", "AvgLiteralDensity", "AvgMethodCallRate",
        "AvgMethodCallTokenDensity", "AvgDeclarationDensity",
        "AvgDeclarationRate",
    ),
    "AvgKeywordsDensity", "AvgLiteralsDensity",
    "AvgMethodCallRate", "AvgMethodCallDensityTokens",
}
_STD_METRICS = {
    *_scoped_names(
        "StdKeywordDensity", "StdLiteralDensity", "StdMethodCallRate",
        "StdMethodCallTokenDensity", "StdDeclarationDensity",
        "StdDeclarationRate",
    ),
    "StdKeywordsDensity", "StdLiteralsDensity",
    "StdMethodCallRate", "StdMethodCallDensityTokens",
}
_MAX_METRICS = {
    *_scoped_names(
        "MaxKeywordDensity", "MaxLiteralDensity", "MaxMethodCallRate",
        "MaxMethodCallTokenDensity", "MaxDeclarationDensity",
        "MaxDeclarationRate",
    ),
    "maxKeywordsDensity", "maxLiteralsDensity",
    "maxMethodCallRate", "maxMethodCallDensityTokens",
}
_MIN_METRICS = {
    *_scoped_names(
        "MinKeywordDensity", "MinLiteralDensity", "MinMethodCallRate",
        "MinMethodCallTokenDensity", "MinDeclarationDensity",
        "MinDeclarationRate",
    ),
    "minKeywordsDensity", "minLiteralsDensity",
    "minMethodCallRate", "minMethodCallDensityTokens",
}

_FUNCTION_ALL_SENTINEL_BASES = {
    "AvgFunctionLength", "StdFunctionLength", "MaxFunctionLength", "MinFunctionLength",
    "AvgParameterCount", "StdParameterCount", "MaxParameterCount", "MinParameterCount",
    "avgFunctionLength", "avgParams", "stdParams",
}

_BARE_ALL_SCOPE_METRICS = {
    "CommentWordShare",
    "CharacterCount",
    "CodeCharacterCount",
    "KeywordDensity", "AvgKeywordDensity", "StdKeywordDensity",
    "MaxKeywordDensity", "MinKeywordDensity",
    "LiteralDensity", "AvgLiteralDensity", "StdLiteralDensity",
    "MaxLiteralDensity", "MinLiteralDensity",
    "MethodCallRate", "AvgMethodCallRate", "StdMethodCallRate",
    "MaxMethodCallRate", "MinMethodCallRate",
    "MethodCallTokenDensity", "AvgMethodCallTokenDensity",
    "StdMethodCallTokenDensity", "MaxMethodCallTokenDensity",
    "MinMethodCallTokenDensity",
    "AvgIdentifierLength", "StdIdentifierLength",
    "MaxIdentifierLength", "MinIdentifierLength",
    "IdentifierDensity", "AvgIdentifierDensity", "StdIdentifierDensity",
    "MaxIdentifierDensity", "MinIdentifierDensity",
    "AvgWordsPerIdentifier", "StdWordsPerIdentifier",
    "MaxWordsPerIdentifier", "MinWordsPerIdentifier",
    "OverDescriptiveRatioGE2", "OverDescriptiveRatioGE3",
    "CamelCaseRatio", "SnakeCaseRatio", "EndsWithDigitsRatio",
    "AvgFunctionLength", "StdFunctionLength", "MaxFunctionLength",
    "MinFunctionLength", "AvgParameterCount", "StdParameterCount",
    "MaxParameterCount", "MinParameterCount",
    "DeclarationDensity", "AvgDeclarationDensity", "StdDeclarationDensity",
    "MaxDeclarationDensity", "MinDeclarationDensity",
    "DeclarationRate", "AvgDeclarationRate", "StdDeclarationRate",
    "MaxDeclarationRate", "MinDeclarationRate",
    "Halstead_n1", "Halstead_n2", "Halstead_N1", "Halstead_N2",
    "HalsteadVolume", "HalsteadDifficulty",
    "UnigramVocabularySize", "UnigramDensity", "UnigramRepetition",
    "BigramEntropy", "BigramUniqueness",
    "TrigramEntropy", "TrigramUniqueness",
}


def _strip_scope_suffix(metric_name):
    for suffix in ("_LA", "_LD", "_ALL"):
        if metric_name.endswith(suffix):
            return metric_name[: -len(suffix)]
    return metric_name


def _uses_all_sentinel(metric_name):
    return _strip_scope_suffix(metric_name) in _FUNCTION_ALL_SENTINEL_BASES


def _strip_all_sentinel(lines):
    if lines and lines[0].startswith(_ALL_SPLIT_PREFIX):
        return lines[1:]
    return lines


def _scope_lines(metric_name, added_lines, deleted_lines, all_lines):
    """Return the appropriate line list based on the metric name suffix."""
    if metric_name in _BARE_ALL_SCOPE_METRICS:
        return all_lines if _uses_all_sentinel(metric_name) else _strip_all_sentinel(all_lines)
    if metric_name.endswith("_LD"):
        return deleted_lines
    elif metric_name.endswith("_ALL"):
        return all_lines if _uses_all_sentinel(metric_name) else _strip_all_sentinel(all_lines)
    else:
        return added_lines  # default: LA scope


def _per_file_scope(metric_name):
    """Return the scope string for _get_lines_per_file based on metric name."""
    if metric_name in _BARE_ALL_SCOPE_METRICS:
        return "all"
    if metric_name.endswith("_LD"):
        return "deleted"
    elif metric_name.endswith("_ALL"):
        return "all"
    else:
        return "added"


def _flat_scope(metric_name):
    """Return the flat scope key used by the lazy diff cache."""
    if metric_name in _BARE_ALL_SCOPE_METRICS or metric_name.endswith("_ALL"):
        return "ALL"
    if metric_name.endswith("_LD"):
        return "LD"
    return "LA"


def _flat_value(metric_name, helper_func, target_lines, flat_scope, diff_helper_cache):
    """Return helper(target_lines), using cache when the ALL sentinel is valid."""
    if diff_helper_cache is not None and (
        flat_scope != "ALL" or _uses_all_sentinel(metric_name)
    ):
        return diff_helper_cache.get_flat(id(helper_func), flat_scope, helper_func)
    return helper_func(target_lines) if target_lines else []


def _per_file_values(helper_func, files_lines, diff_helper_cache=None, pf_scope=None):
    if diff_helper_cache is not None and pf_scope is not None:
        return [
            float(v)
            for v in diff_helper_cache.get_per_file(id(helper_func), pf_scope, helper_func)
        ]
    return [float(helper_func(fl)) for fl in files_lines if fl]


def compute_stylometry_diff(
    ctx: CommitContext,
    metric_name: str,
    helper_func=None,
) -> float:
    """Return the value of a single diff-based stylometry metric for one commit.

    Parameters
    ----------
    ctx : CommitContext
        Per-commit container. Reads ``ctx.java_mods``, ``ctx.added_lines``,
        ``ctx.deleted_lines``, ``ctx.all_lines``, ``ctx.line_cache`` (when
        ``--opt`` is active), and ``ctx.diff_helper_cache`` (always set
        when diff metrics are requested).
    metric_name : str
        Name of the metric to compute.
    helper_func : callable, optional
        Pre-loaded primitive helper for this metric. ``None`` triggers a
        NaN return.

    Returns
    -------
    float
        Computed metric value.
    """
    if helper_func is None:
        return np.nan

    java_mods = ctx.java_mods
    added_lines = ctx.added_lines
    deleted_lines = ctx.deleted_lines
    all_lines = ctx.all_lines
    line_cache = ctx.line_cache
    diff_helper_cache = ctx.diff_helper_cache

    target_lines = _scope_lines(metric_name, added_lines, deleted_lines, all_lines)

    def _get_files_lines(scope):
        """Return per-file line lists, from cache when available."""
        if line_cache is not None:
            key = f"per_file_{scope}"  # per_file_added / per_file_deleted / per_file_all
            return line_cache[key]
        return _get_lines_per_file(java_mods, scope)

    # ----- identifier-based metrics (helper returns List[str]) -----
    if metric_name == "AvgIdentifierLengthDiff" or metric_name in _IDENT_METRICS:
        lines_to_use = added_lines if metric_name == "AvgIdentifierLengthDiff" else target_lines
        if not lines_to_use:
            return 0.0
        # Determine scope key for cache lookup
        flat_scope = "LA" if metric_name == "AvgIdentifierLengthDiff" else _flat_scope(metric_name)
        identifiers = _flat_value(
            metric_name, helper_func, lines_to_use, flat_scope, diff_helper_cache
        )
        if not identifiers:
            return 0.0
        lengths = [len(ident) for ident in identifiers]
        if "Density" in metric_name:
            total_tokens = _count_javalang_tokens_from_lines(lines_to_use)
            density = len(identifiers) / total_tokens if total_tokens else 0.0
            pf_scope = _per_file_scope(metric_name)
            if metric_name.startswith("Avg"):
                return _per_file_agg(
                    helper_func, _get_files_lines(pf_scope), "density_avg",
                    diff_helper_cache=diff_helper_cache, pf_scope=pf_scope,
                )
            elif metric_name.startswith("Std"):
                return _per_file_agg(
                    helper_func, _get_files_lines(pf_scope), "density_std",
                    diff_helper_cache=diff_helper_cache, pf_scope=pf_scope,
                )
            elif metric_name.startswith("Max") or metric_name.startswith("max"):
                return _per_file_agg(
                    helper_func, _get_files_lines(pf_scope), "density_max",
                    diff_helper_cache=diff_helper_cache, pf_scope=pf_scope,
                )
            elif metric_name.startswith("Min") or metric_name.startswith("min"):
                return _per_file_agg(
                    helper_func, _get_files_lines(pf_scope), "density_min",
                    diff_helper_cache=diff_helper_cache, pf_scope=pf_scope,
                )
            else:
                return density
        elif metric_name in (
            "StdIdentifierLength", "StdIdentifierLength_LA", "StdIdentifierLength_LD", "StdIdentifierLength_ALL"
        ):
            # Std needs ≥2 samples; single-sample case returns 0.0, not NaN.
            return float(np.std(lengths, ddof=0)) if len(lengths) > 1 else 0.0
        elif metric_name in (
            "MaxIdentifierLength", "MaxIdentifierLength_LA", "MaxIdentifierLength_LD", "MaxIdentifierLength_ALL",
            "maxIdentifierLength", "maxIdentifierLength_LA", "maxIdentifierLength_LD", "maxIdentifierLength_ALL"
        ):
            return float(max(lengths)) if lengths else 0.0
        elif metric_name in (
            "MinIdentifierLength", "MinIdentifierLength_LA", "MinIdentifierLength_LD", "MinIdentifierLength_ALL",
            "minIdentifierLength", "minIdentifierLength_LA", "minIdentifierLength_LD", "minIdentifierLength_ALL"
        ):
            return float(min(lengths)) if lengths else 0.0
        else:
            return float(np.mean(lengths)) if lengths else 0.0

    # ----- words-per-identifier metrics -----
    elif metric_name in _WORDS_METRICS:
        if not target_lines:
            return 0.0
        if metric_name in _PER_FILE_WORDS:
            pf_scope = _per_file_scope(metric_name)
            files_lines = _get_files_lines(pf_scope)
            per_file = _per_file_values(
                helper_func, files_lines, diff_helper_cache=diff_helper_cache,
                pf_scope=pf_scope,
            )
            if metric_name.startswith("Std"):
                # Std needs ≥2 files; single-file case returns 0.0.
                return float(np.std(per_file, ddof=0)) if len(per_file) > 1 else 0.0
            elif metric_name.startswith("Max"):
                return float(max(per_file)) if per_file else 0.0
            else:  # Min
                return float(min(per_file)) if per_file else 0.0
        else:
            flat_scope = _flat_scope(metric_name)
            return float(_flat_value(
                metric_name, helper_func, target_lines, flat_scope, diff_helper_cache
            ))

    # ----- generic scalar metrics (helper returns float) -----
    else:
        if metric_name in _AVG_METRICS:
            # Unweighted mean of per-file densities (vs the bare commit-level
            # variant which is token-weighted across all files concatenated).
            pf_scope = _per_file_scope(metric_name)
            files_lines = _get_files_lines(pf_scope)
            per_file = _per_file_values(
                helper_func, files_lines, diff_helper_cache=diff_helper_cache,
                pf_scope=pf_scope,
            )
            return float(np.mean(per_file)) if per_file else 0.0
        elif metric_name in _STD_METRICS:
            pf_scope = _per_file_scope(metric_name)
            files_lines = _get_files_lines(pf_scope)
            per_file = _per_file_values(
                helper_func, files_lines, diff_helper_cache=diff_helper_cache,
                pf_scope=pf_scope,
            )
            # Std needs ≥2 files; single-file case returns 0.0.
            return float(np.std(per_file, ddof=0)) if len(per_file) > 1 else 0.0
        elif metric_name in _MAX_METRICS:
            pf_scope = _per_file_scope(metric_name)
            files_lines = _get_files_lines(pf_scope)
            per_file = _per_file_values(
                helper_func, files_lines, diff_helper_cache=diff_helper_cache,
                pf_scope=pf_scope,
            )
            return float(max(per_file)) if per_file else 0.0
        elif metric_name in _MIN_METRICS:
            pf_scope = _per_file_scope(metric_name)
            files_lines = _get_files_lines(pf_scope)
            per_file = _per_file_values(
                helper_func, files_lines, diff_helper_cache=diff_helper_cache,
                pf_scope=pf_scope,
            )
            return float(min(per_file)) if per_file else 0.0
        else:
            if not target_lines:
                return 0.0
            flat_scope = _flat_scope(metric_name)
            return float(_flat_value(
                metric_name, helper_func, target_lines, flat_scope, diff_helper_cache
            ))


def _per_file_agg(helper_func, files_lines, agg_type, diff_helper_cache=None, pf_scope=None):
    """Compute per-file identifier density aggregation (std/max/min)."""
    fn_id = id(helper_func)

    per_file = []
    if diff_helper_cache is not None and pf_scope is not None:
        # Use lazy cache: get_per_file fills on first call, reuses on subsequent calls.
        # The cached list excludes empty file entries (built with `if fl`), so we must
        # iterate files_lines to get word counts and zip with cached ids carefully.
        cached_ids = diff_helper_cache.get_per_file(fn_id, pf_scope, helper_func)
        ci = 0  # index into cached_ids (skips empty files)
        for fl in files_lines:
            if not fl:
                continue
            ids = cached_ids[ci] if ci < len(cached_ids) else []
            ci += 1
            tw = _count_javalang_tokens_from_lines(fl)
            per_file.append(len(ids) / tw if tw else 0.0)
    else:
        for fl in files_lines:
            ids = helper_func(fl) if fl else []
            tw = _count_javalang_tokens_from_lines(fl)
            per_file.append(len(ids) / tw if tw else 0.0)

    if agg_type == "density_avg":
        return float(np.mean(per_file)) if per_file else 0.0
    elif agg_type == "density_std":
        # Std needs ≥2 files; single-file case returns 0.0.
        return float(np.std(per_file, ddof=0)) if len(per_file) > 1 else 0.0
    elif agg_type == "density_max":
        return float(max(per_file)) if per_file else 0.0
    else:  # min
        return float(min(per_file)) if per_file else 0.0
