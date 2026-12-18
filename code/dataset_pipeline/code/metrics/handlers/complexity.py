#!/usr/bin/env python3
"""Summarise per-file changes in Java complexity.
SecurityPatterns_LA uses added lines and bypasses the full-source file limit.
"""
import re
import numpy as np

from context import CommitContext


# Text rules for SecurityPatterns_LA.

# Single-line patterns. String/char literals are processed BEFORE block and
# line comments so that comment-like tokens inside string contents are not
# misinterpreted (e.g. ``"/* fake */"``).
_RE_STRING_LITERAL = re.compile(r'"(?:\\.|[^"\\])*"')
_RE_CHAR_LITERAL   = re.compile(r"'(?:\\.|[^'\\])*'")
_RE_BLOCK_COMMENT  = re.compile(r"/\*.*?\*/", re.DOTALL)
_RE_LINE_COMMENT   = re.compile(r"//.*")

# Lines that declare a Java *element* rather than execute a statement.
# Filtered out of the denominator so that adding a new file does not
# inflate the statement count with package/import/type-declaration lines.
_RE_PACKAGE_IMPORT = re.compile(r"^\s*(package|import)\s")
_RE_TYPE_DECL = re.compile(
    r"^\s*"
    r"(?:@\w+(?:\.\w+)*(?:\([^)]*\))?\s+)*"
    r"(?:(?:public|private|protected|static|final|abstract|"
    r"sealed|non-sealed|default)\s+)*"
    r"(?:class|interface|enum|record|@interface)\s+\w+"
)


def _strip_comments_and_literals(lines):
    """Mask single-line literals and remove comments before counting patterns.
    Removing a block comment can join lines. Java text blocks are not handled.
    """
    stripped_lits = [
        _RE_CHAR_LITERAL.sub("''", _RE_STRING_LITERAL.sub('""', l))
        for l in lines
    ]
    joined = "\n".join(stripped_lits)
    joined = _RE_BLOCK_COMMENT.sub("", joined)
    return [_RE_LINE_COMMENT.sub("", l) for l in joined.split("\n")]


def _is_non_statement_decl(line):
    """True for lines that are Java declarations rather than statements:
    ``package`` / ``import`` declarations and class/interface/enum/record/
    ``@interface`` declarations (with optional modifiers and annotations).
    Method/constructor signatures are NOT filtered — like control-flow
    headers, they open a block whose contents are statements."""
    return bool(_RE_PACKAGE_IMPORT.match(line) or _RE_TYPE_DECL.match(line))


_COMPLEXITY_ALIASES = {
    "MaxCC": "MaxCyclomaticComplexity",
    "MinCC": "MinCyclomaticComplexity",
    "nestingDepth": "AvgNestingDepth",
    "BranchingFactor": "AvgBranchingFactor",
    "SecurityPatterns": "AvgSecurityPatterns",
    "SecurityPatterns_added_only": "SecurityPatterns_LA",
    "maxSecurityPatterns": "MaxAbsSecurityPatternsDelta",
}


# Metrics where the helper must be loaded from a module (delta = after - before).
_COMPLEXITY_HELPERS = {
    "AvgCyclomaticComplexity":   ("cyclomatic_complexity", "_calculate_cyclomatic_complexity"),
    "StdCyclomaticComplexity":   ("cyclomatic_complexity", "_calculate_cyclomatic_complexity"),
    "MaxCyclomaticComplexity":   ("cyclomatic_complexity", "_calculate_cyclomatic_complexity"),
    "MinCyclomaticComplexity":   ("cyclomatic_complexity", "_calculate_cyclomatic_complexity"),
    "AvgNestingDepth":           ("nesting_depth",         "_calculate_nesting_depth"),
    "StdNestingDepth":           ("nesting_depth",         "_calculate_nesting_depth"),
    "MaxNestingDepth":           ("nesting_depth",         "_calculate_nesting_depth"),
    "MinNestingDepth":           ("nesting_depth",         "_calculate_nesting_depth"),
    "AvgMeanNestingDepth":       ("avg_nesting_depth",     "_calculate_avg_nesting_depth"),
    "StdMeanNestingDepth":       ("avg_nesting_depth",     "_calculate_avg_nesting_depth"),
    "MaxMeanNestingDepth":       ("avg_nesting_depth",     "_calculate_avg_nesting_depth"),
    "MinMeanNestingDepth":       ("avg_nesting_depth",     "_calculate_avg_nesting_depth"),
    "AvgInternalBranchingFactor": ("branching_factor",     "_calculate_avg_branching_factor"),
    "StdInternalBranchingFactor": ("branching_factor",     "_calculate_avg_branching_factor"),
    "MaxInternalBranchingFactor": ("branching_factor",     "_calculate_avg_branching_factor"),
    "MinInternalBranchingFactor": ("branching_factor",     "_calculate_avg_branching_factor"),
    "AvgBranchingFactor":        ("branching_factor",      "_calculate_branching_factor"),
    "StdBranchingFactor":        ("branching_factor",      "_calculate_branching_factor"),
    "MaxBranchingFactor":        ("branching_factor",      "_calculate_branching_factor"),
    "MinBranchingFactor":        ("branching_factor",      "_calculate_branching_factor"),
    "AvgSecurityPatterns":       ("SecurityPatterns",      "_calculate_security_ratio"),
    "StdSecurityPatterns":       ("SecurityPatterns",      "_calculate_security_ratio"),
    "MaxSecurityPatterns":       ("SecurityPatterns",      "_calculate_security_ratio"),
    "MinSecurityPatterns":       ("SecurityPatterns",      "_calculate_security_ratio"),
    "MaxAbsSecurityPatternsDelta": ("SecurityPatterns",    "_calculate_security_ratio"),
}

# SecurityPatterns_LA uses inline regex, not the module helper.
_INLINE_ONLY = {"SecurityPatterns_LA", "SecurityPatterns_added_only"}

_RE_SECURITY_KW = re.compile(r"\b(try|throw|throws|assert|synchronized)\b")


def get_complexity_helper_spec(metric_name: str):
    """Return (module_name, fn_name) for module-backed complexity metrics, or None."""
    metric_name = _COMPLEXITY_ALIASES.get(metric_name, metric_name)
    return _COMPLEXITY_HELPERS.get(metric_name)


def compute_complexity(
    ctx: CommitContext,
    metric_name: str,
    helper_func=None,
) -> float:
    """Summarise after-minus-before values for eligible files.
    A new file contributes its after value and a deletion contributes its negated before value.
    """
    metric_name = _COMPLEXITY_ALIASES.get(metric_name, metric_name)

    # Inline-only metric: uses diff lines, bypasses LOC guard and full-source cache.
    # Pipeline:
    #   1. Strip string/char literal contents, line comments, and block
    #      comments so security keywords inside them do not match (#5).
    #   2. Drop lines that are Java declarations (package, import, class,
    #      interface, enum, record, @interface) — they are not executable
    #      statements (#6).
    #   3. Numerator: regex matches of the security-keyword set.
    #      Denominator: cleaned, non-declaration lines ending in ``;`` or ``{``.
    if metric_name in _INLINE_ONLY:
        added_lines_code = ctx.added_lines_code
        if not added_lines_code:
            return 0.0
        cleaned = _strip_comments_and_literals(added_lines_code)
        statement_lines = [
            l for l in cleaned
            if (l.strip().endswith(";") or l.strip().endswith("{"))
            and not _is_non_statement_decl(l)
        ]
        stmts = len(statement_lines)
        text = "\n".join(cleaned)
        security = len(_RE_SECURITY_KW.findall(text))
        return float(security / stmts) if stmts > 0 else 0.0

    # Full-source metric: requires the LOC-guard-safe subset of mods.
    # When the guard left nothing, the metric is undefined.
    if ctx.full_source_guard_triggered and not ctx.complexity_java_mods:
        return np.nan

    java_mods = ctx.complexity_java_mods
    complexity_cache = ctx.complexity_cache

    if helper_func is None:
        return np.nan

    deltas = []
    for mf in java_mods:
        file_path = mf.new_path or mf.old_path or ""
        change_type = getattr(mf, "change_type", None)
        change_name = change_type.name if change_type is not None else "MODIFY"

        if complexity_cache is not None:
            cache_key = (file_path, id(helper_func))
            if cache_key in complexity_cache:
                val_before, val_after = complexity_cache[cache_key]
            else:
                # Should not happen if cache was built correctly, but fall back
                code_before = mf.source_code_before or ""
                code_after  = mf.source_code or ""
                before_exists = bool(code_before.strip())
                after_exists  = bool(code_after.strip())
                val_before = helper_func(code_before) if before_exists else np.nan
                val_after  = helper_func(code_after)  if after_exists  else np.nan
        else:
            code_before = mf.source_code_before or ""
            code_after  = mf.source_code or ""
            before_exists = bool(code_before.strip())
            after_exists  = bool(code_after.strip())
            val_before = helper_func(code_before) if before_exists else np.nan
            val_after  = helper_func(code_after)  if after_exists  else np.nan

        before_ok = not (isinstance(val_before, float) and np.isnan(val_before))
        after_ok  = not (isinstance(val_after,  float) and np.isnan(val_after))

        if not before_ok and not after_ok:
            # Both sides failed to parse: no information at all → NaN.
            delta = np.nan
        elif change_name == "ADD":
            delta = val_after if after_ok else 0.0
        elif change_name == "DELETE":
            delta = -val_before if before_ok else 0.0
        else:  # MODIFY / RENAME
            delta = (val_after - val_before) if (before_ok and after_ok) else 0.0

        deltas.append(float(delta))

    return _aggregate_deltas(metric_name, deltas)


def _aggregate_deltas(metric_name, deltas):
    """NaN-aware aggregation across per-file deltas.

    Per-file deltas can be NaN when both pre- and post-versions of a file
    failed to parse (catastrophic — rare with tree-sitter). Using plain
    np.mean/np.std/max/min would let a single NaN poison the whole commit
    (np.mean), or worse, produce order-dependent results (Python's max/min
    return NaN if the NaN happens to come first in the iteration order).

    We use np.nanmean / np.nanstd / np.nanmax / np.nanmin to ignore NaN
    entries — files with valid deltas determine the commit-level value.
    Only when ALL files in the commit are NaN (truly no usable data) does
    the metric remain NaN.
    """
    if not deltas:
        return 0.0
    arr = np.asarray(deltas, dtype=float)
    if np.all(np.isnan(arr)):
        return float("nan")
    if metric_name.startswith("Std"):
        # Std needs ≥2 non-NaN values; single non-NaN case returns 0.0.
        valid = arr[~np.isnan(arr)]
        return float(np.std(valid, ddof=0)) if valid.size > 1 else 0.0
    if metric_name.startswith("Max") and metric_name != "MaxAbsSecurityPatternsDelta":
        return float(np.nanmax(arr))
    if metric_name.startswith("Min"):
        return float(np.nanmin(arr))
    if metric_name == "MaxAbsSecurityPatternsDelta":
        # Return the signed per-file delta with the largest absolute value.
        valid = arr[~np.isnan(arr)]
        if valid.size == 0:
            return float("nan")
        # Select by magnitude but report the signed change.
        return float(valid[int(np.argmax(np.abs(valid)))])
    return float(np.nanmean(arr))
