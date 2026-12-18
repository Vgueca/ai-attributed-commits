#!/usr/bin/env python3
"""Compute Java metrics for the commit hashes in a CSV file.
See the metrics README for commands, history and size limits.
"""

import argparse
import os
import sys
import importlib.util
import logging
import subprocess
import traceback
from pathlib import Path
from typing import List
from collections import defaultdict

import numpy as np
import pandas as pd
import yaml

# Registry: metric name lists and routing sets
from registry import (
    ALL_METRICS, ALL_METRICS_LIST,
    HISTORICAL_METRICS, SIMPLE_METRICS, COMPLEXITY_METRICS,
    COMMENT_METRICS, DIFF_EXTENDED,
)

# Per-commit container + cache builders (run once per commit before dispatch)
from context import CommitContext, build_complexity_cache, build_diff_helper_cache

# Handler functions — one per metric family
from handlers.historical import compute_historical
from git_paths import subsystem_name
from handlers.simple import compute_simple
from handlers.complexity import compute_complexity, get_complexity_helper_spec
from handlers.stylometry_inline import (
    compute_stylometry_inline, INLINE_DISPATCH, _JAVA_MODS_HANDLERS,
)
from handlers.stylometry_diff import compute_stylometry_diff

# Shared diff-line helpers used directly in the traversal loop
from utils.diff_utils import (
    _get_added_lines, _get_deleted_lines,
    _get_lines_per_file,
)
from utils.line_utils import _strip_comment_only_lines

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("compute_metrics")


OUTLIER_MAX_LINES = 10_000
OUTLIER_MAX_FILES = 100
FULL_SOURCE_GUARD_MAX_LOC = int(os.environ.get("METRICS_FULL_SOURCE_GUARD_MAX_LOC", "2000"))
FULL_SOURCE_GUARD_EXEMPT_COMPLEXITY_METRICS = {
    "SecurityPatterns_LA",
    "SecurityPatterns_added_only",
}
COMMIT_METADATA_INT_COLUMNS = {
    "large_change_metric_skip",
    "full_source_guard_triggered",
    "full_source_guard_skipped_files",
    "full_source_guard_max_file_loc",
}


# Module loader (used for complexity helpers and stylometry-diff helpers)

def load_module(metric_name: str):
    """Dynamically load primitives/<metric_name>.py and return the module."""
    primitives_dir = Path(__file__).parent / "primitives"
    metric_file = primitives_dir / f"{metric_name}.py"
    if not metric_file.exists():
        logger.error(f"Metric file not found: {metric_file}")
        return None
    try:
        spec = importlib.util.spec_from_file_location(f"primitives.{metric_name}", metric_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception as e:
        logger.error(f"Failed to load metric {metric_name}: {e}\n{traceback.format_exc()}")
        return None


# Default value per metric type

def _default_value(metric_name: str):
    if metric_name == "AGE": # AGE is the only historical metric that defaults to 0.0 instead of NaN
        return 0.0
    if metric_name in HISTORICAL_METRICS:    
        return np.nan
    if metric_name in COMPLEXITY_METRICS:
        return np.nan
    return 0.0


def _is_outlier_shortstat(added_lines: int, deleted_lines: int, files_changed: int) -> bool:
    """Return True when lightweight commit stats already exceed outlier thresholds."""
    return ((added_lines + deleted_lines) > OUTLIER_MAX_LINES) or (files_changed > OUTLIER_MAX_FILES)


def _java_change_size(repo_path: Path, commit_hash: str) -> tuple:
    """(Java files, added lines, deleted lines) of a commit against its first parent.

    Counted as pydriller's ``modified_files`` counts them (rename detection on; a file is Java when its new
    path, or its old path if it was deleted, ends in ``.java``), which is also the SZZ cap's count
    (``cap_counts: java_files_and_lines``). Reads only ``git diff-tree --numstat``, no patches.
    """
    out = subprocess.run(["git", "-C", str(repo_path), "diff-tree", "-r", "-M", "--root", "--numstat", "-z",
                          "--no-commit-id", commit_hash], capture_output=True, check=True).stdout
    tokens = out.decode("utf-8", "replace").split("\0")
    files = added = deleted = 0
    i = 0
    while i < len(tokens):
        entry = tokens[i].lstrip("\n")
        i += 1
        if not entry:
            continue
        a, d, path = entry.split("\t", 2)
        if path == "":                      # rename: the old and the new path follow
            path = tokens[i + 1]
            i += 2
        if path.endswith(".java"):
            files += 1
            added += int(a) if a != "-" else 0
            deleted += int(d) if d != "-" else 0
    return files, added, deleted


def _ensure_valid_head(repo_path: Path) -> None:
    """Ensure Git has a valid HEAD before PyDriller starts traversal."""
    ok = subprocess.run(
        ["git", "-C", str(repo_path), "rev-parse", "--verify", "HEAD"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if ok.returncode == 0:
        return

    refs = subprocess.run(
        [
            "git", "-C", str(repo_path), "for-each-ref",
            "--format=%(refname)", "refs/remotes/origin/HEAD",
            "refs/heads", "refs/remotes",
        ],
        text=True,
        capture_output=True,
        check=True,
    ).stdout.splitlines()
    for ref in refs:
        checkout = subprocess.run(
            ["git", "-C", str(repo_path), "checkout", "--quiet", ref],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if checkout.returncode == 0:
            logger.warning("Repository HEAD was invalid; checked out %s", ref)
            return

    raise RuntimeError(f"Repository has no checkoutable ref: {repo_path}")


def _text_loc(text: str) -> int:
    """Return line count for a source blob."""
    return len(text.splitlines()) if text else 0


def _partition_full_source_guard_mods(java_mods: list):
    """Split Java modified files into safe/full-source-heavy subsets.

    The guard only applies to metrics that need full file contents or AST parsing.
    Commits still keep all non-full-source metrics, while heavy files are skipped
    only for the affected complexity family.
    """
    safe_mods = []
    skipped_mods = []
    max_file_loc = 0

    for mf in java_mods:
        code_before = mf.source_code_before or ""
        code_after = mf.source_code or ""
        file_loc = max(_text_loc(code_before), _text_loc(code_after))

        max_file_loc = max(max_file_loc, file_loc)

        if file_loc > FULL_SOURCE_GUARD_MAX_LOC:
            skipped_mods.append(mf)
        else:
            safe_mods.append(mf)

    return safe_mods, skipped_mods, max_file_loc


# Per-commit helpers — extracted from the main loop to keep run() readable.


def _take_hist_snapshot(
    file_last_change, developer_experience,
    developer_changes_by_date, developer_subsystem_experience,
    file_last_commit_hash,
):
    """Return a shallow-copy snapshot of the five accumulated history dicts.

    Lists inside ``developer_changes_by_date`` are shared by reference; that
    is safe because the orchestrator only mutates them AFTER the per-commit
    metric loop completes (via ``_update_history``).
    """
    return {
        "file_last_change": file_last_change.copy(),
        "developer_experience": developer_experience.copy(),
        "developer_changes_by_date": developer_changes_by_date.copy(),
        "developer_subsystem_experience": developer_subsystem_experience.copy(),
        "file_last_commit_hash": file_last_commit_hash.copy(),
    }


def _build_commit_context(
    commit, all_mods, java_mods, valid_metrics, helper_functions,
    stylometry_diff_metrics, use_line_cache, hist_snapshot, file_authors,
) -> CommitContext:
    """Build the per-commit container with pre-extracted lines and caches.

    All cache builders are skipped when no metric in their family was
    requested, so unused work is not done.
    """
    complexity_java_mods, skipped_full_source_mods, max_file_loc = (
        _partition_full_source_guard_mods(java_mods)
    )
    full_source_guard_triggered = bool(skipped_full_source_mods)

    # Pre-extract diff lines once. The split sentinel at index 0 of the ALL
    # variants lets FunctionMetricsDiff._ALL recover the LA/LD boundary.
    added_lines_all = _get_added_lines(java_mods)
    deleted_lines_all = _get_deleted_lines(java_mods)
    _sentinel_full = f"__ALL_SPLIT__{len(added_lines_all)}"
    all_changed_lines = [_sentinel_full] + added_lines_all + deleted_lines_all
    added_lines_code = _strip_comment_only_lines(added_lines_all)
    deleted_lines_code = _strip_comment_only_lines(deleted_lines_all)
    _sentinel_code = f"__ALL_SPLIT__{len(added_lines_code)}"
    all_changed_code = [_sentinel_code] + added_lines_code + deleted_lines_code

    # Opt-in LineCache: per-file partitions for Std/Max/Min diff aggregations.
    if use_line_cache:
        line_cache = {
            "LA_all": added_lines_all,
            "LD_all": deleted_lines_all,
            "ALL_all": all_changed_lines,
            "LA_code": added_lines_code,
            "LD_code": deleted_lines_code,
            "ALL_code": all_changed_code,
            "per_file_added": _get_lines_per_file(java_mods, "added"),
            "per_file_deleted": _get_lines_per_file(java_mods, "deleted"),
            "per_file_all": _get_lines_per_file(java_mods, "all"),
        }
    else:
        line_cache = None

    lt_values = [
        len((mf.source_code_before or "").splitlines())
        for mf in java_mods if mf.source_code_before
    ]

    # Complexity parse cache: one parse per (file, helper) pair, reused
    # across the up to 15 complexity-family metrics that share a helper.
    complexity_metrics_requested = [
        m for m in valid_metrics
        if m in COMPLEXITY_METRICS
        and m not in FULL_SOURCE_GUARD_EXEMPT_COMPLEXITY_METRICS
    ]
    if complexity_metrics_requested and complexity_java_mods:
        complexity_helpers_needed = {
            m: helper_functions[m]
            for m in complexity_metrics_requested
            if m in helper_functions and callable(helper_functions[m])
        }
        complexity_cache = build_complexity_cache(
            complexity_java_mods, complexity_helpers_needed
        )
    else:
        complexity_cache = None

    # Diff-helper cache: one helper call per (helper_fn, scope) pair.
    diff_metrics_requested = [m for m in valid_metrics if m in stylometry_diff_metrics]
    if diff_metrics_requested and java_mods:
        diff_helpers_needed = {
            m: helper_functions[m]
            for m in diff_metrics_requested
            if m in helper_functions and callable(helper_functions[m])
        }
        diff_helper_cache = build_diff_helper_cache(
            diff_helpers_needed,
            diff_metrics_requested,
            added_lines_all, deleted_lines_all, all_changed_lines,
            line_cache,
            java_mods=java_mods,
        )
    else:
        diff_helper_cache = None

    # Apply change limits to Java files only.
    _la, _ld, _nf = len(added_lines_all), len(deleted_lines_all), len(java_mods)
    is_outlier = (_la + _ld > OUTLIER_MAX_LINES) or (_nf > OUTLIER_MAX_FILES)

    return CommitContext(
        commit=commit,
        all_mods=all_mods,
        java_mods=java_mods,
        complexity_java_mods=complexity_java_mods,
        added_lines=added_lines_all,
        deleted_lines=deleted_lines_all,
        all_lines=all_changed_lines,
        added_lines_code=added_lines_code,
        deleted_lines_code=deleted_lines_code,
        all_lines_code=all_changed_code,
        lt_values=lt_values,
        is_outlier=is_outlier,
        full_source_guard_triggered=full_source_guard_triggered,
        skipped_full_source_mods=skipped_full_source_mods,
        max_file_loc=max_file_loc,
        hist=hist_snapshot,
        file_authors=file_authors,
        line_cache=line_cache,
        complexity_cache=complexity_cache,
        diff_helper_cache=diff_helper_cache,
    )


def _dispatch_metric(
    ctx: CommitContext, metric_name: str,
    helper_functions: dict, stylometry_diff_metrics: set,
) -> float:
    """Compute one metric value for one commit, routing on metric family.

    Non-historical metrics return NaN for outlier commits (the caller is
    responsible for not invoking this on a historical metric when outlier).
    """
    if metric_name in HISTORICAL_METRICS:
        return compute_historical(ctx, metric_name)
    if ctx.is_outlier:
        return float("nan")
    if metric_name in SIMPLE_METRICS:
        return compute_simple(ctx, metric_name)
    if metric_name in COMPLEXITY_METRICS:
        return compute_complexity(
            ctx, metric_name, helper_func=helper_functions.get(metric_name),
        )
    if metric_name in stylometry_diff_metrics:
        return compute_stylometry_diff(
            ctx, metric_name, helper_func=helper_functions.get(metric_name),
        )
    return compute_stylometry_inline(ctx, metric_name)


# Main optimized computation engine (single repository traversal)

def run(
    df: pd.DataFrame,
    repo_path: Path,
    metrics: List[str],
    verbose: bool = True,
    use_line_cache: bool = False,
    skip_historical: bool = False,
) -> pd.DataFrame:
    """
    Compute all requested metrics in a single repository traversal.

    Dispatches each metric to the appropriate handler function. Historical
    state is accumulated over the full history so that metrics see the
    correct context prior to each target commit.

    Parameters
    ----------
    use_line_cache : bool
        When True (--opt), pre-compute all diff line sets once per commit and
        pass a LineCache dict to handlers, avoiding redundant re-extraction
        inside each _LD/_ALL wrapper.
    skip_historical : bool
        When True (--skip-historical), remove HISTORICAL_METRICS from the
        requested set and skip _update_history() and the hist snapshot on
        every commit. Enables fast computation of non-historical metrics.
    """
    from pydriller import Repository

    # Metric routing sets (derived once)
    stylometry_inline = set(INLINE_DISPATCH.keys()) | set(_JAVA_MODS_HANDLERS.keys())
    stylometry_diff_metrics = set(DIFF_EXTENDED.keys())
    stylometry_metrics = stylometry_inline | stylometry_diff_metrics

    # Load helper functions for complexity and diff-based metrics
    _module_cache: dict = {}

    def _load_module_cached(module_name):
        if module_name not in _module_cache:
            _module_cache[module_name] = load_module(module_name)
        return _module_cache[module_name]

    helper_functions: dict = {}
    for metric_name in metrics:
        if metric_name in COMPLEXITY_METRICS:
            if metric_name in FULL_SOURCE_GUARD_EXEMPT_COMPLEXITY_METRICS:
                helper_functions[metric_name] = True  # sentinel for inline-only
                continue
            spec = get_complexity_helper_spec(metric_name)
            if spec is None:
                continue
            mod_name, fn_name = spec
            module = _load_module_cached(mod_name)
            if module:
                helper_functions[metric_name] = getattr(module, fn_name, None)
        elif metric_name in DIFF_EXTENDED:
            mod_name, fn_name = DIFF_EXTENDED[metric_name]
            module = _load_module_cached(mod_name)
            if module:
                helper_functions[metric_name] = getattr(module, fn_name, None)

    # Drop historical metrics when --skip-historical is active
    if skip_historical:
        skipped = [m for m in metrics if m in HISTORICAL_METRICS]
        if skipped:
            logger.info(
                f"--skip-historical: dropping {len(skipped)} historical metric(s): "
                + ", ".join(skipped)
            )
        metrics = [m for m in metrics if m not in HISTORICAL_METRICS]

    # Validate metrics
    valid_metrics = []
    for metric_name in metrics:
        if metric_name in HISTORICAL_METRICS or metric_name in SIMPLE_METRICS:
            valid_metrics.append(metric_name)
        elif metric_name in stylometry_inline:
            valid_metrics.append(metric_name)
        elif metric_name in COMPLEXITY_METRICS:
            if helper_functions.get(metric_name) is not None:
                valid_metrics.append(metric_name)
            else:
                logger.warning(f"Skipping {metric_name} (helper function not available)")
        elif metric_name in stylometry_diff_metrics:
            if helper_functions.get(metric_name) is not None:
                valid_metrics.append(metric_name)
            else:
                logger.warning(f"Skipping {metric_name} (helper function not available)")
        else:
            logger.warning(f"Skipping {metric_name} (unknown metric type)")

    if not valid_metrics:
        logger.error("No valid metrics to compute")
        return df

    if verbose:
        logger.info(f"Using optimized single-traversal mode for {len(valid_metrics)} metrics")

    # Initialise result storage and historical state
    result_df = df.copy()
    target_commit_order = list(dict.fromkeys(df["commit_hash"].astype(str).tolist()))
    target_commits = set(target_commit_order)
    all_results = {m: {} for m in valid_metrics}

    file_authors: dict = defaultdict(set)
    file_last_change: dict = {}
    file_last_commit_hash: dict = {}
    developer_experience: dict = defaultdict(int)
    developer_changes_by_date: dict = defaultdict(list)
    developer_subsystem_experience: dict = defaultdict(lambda: defaultdict(int))

    _ensure_valid_head(repo_path)
    # The target CSV limits the output. History can also include commits on other refs.
    repo_kwargs = {
        "include_refs": True,
        "include_remotes": True,
    }
    if skip_historical:
        repo_kwargs["only_commits"] = target_commit_order
    repo = Repository(str(repo_path), **repo_kwargs)
    total_commits = len(target_commits)
    processed = 0
    processed_targets: set[str] = set()

    # Single traversal
    for commit in repo.traverse_commits():
        is_target_commit = commit.hash in target_commits

        # In non-historical workers we do not need to inspect commits that are
        # not part of the assigned chunk. Skipping them here avoids loading
        # expensive diffs for unrelated commits.
        if skip_historical and not is_target_commit:
            continue

        # Fast-path outlier check (skip_historical only): bail out before
        # commit.modified_files materializes full patches and source blobs.
        # The guard is Java-only, as in the full path and in the SZZ cap:
        # the all-files shortstat is an upper bound of the Java counts, so it
        # only decides which commits need the Java count from diff-tree.
        if skip_historical and is_target_commit:
            shortstat_la = int(commit.insertions or 0)
            shortstat_ld = int(commit.deletions or 0)
            shortstat_nf = int(commit.files or 0)

            java_outlier = False
            if _is_outlier_shortstat(shortstat_la, shortstat_ld, shortstat_nf):
                java_nf, java_la, java_ld = _java_change_size(repo_path, commit.hash)
                java_outlier = _is_outlier_shortstat(java_la, java_ld, java_nf)

            if java_outlier:
                logger.warning(
                    f"Outlier commit {commit.hash[:8]}: Java LA={java_la}, LD={java_ld}, "
                    f"NF={java_nf} — skipping non-historical metrics before loading diff"
                )
                all_results.setdefault("large_change_metric_skip", {})[commit.hash] = 1
                for metric_name in valid_metrics:
                    all_results[metric_name][commit.hash] = float("nan")

                processed_targets.add(commit.hash)
                processed += 1
                if verbose and (processed % 50 == 0 or processed == total_commits):
                    logger.info(f"Processed {processed}/{total_commits} commits")
                if processed == total_commits:
                    break
                continue

        all_mods = list(commit.modified_files)
        java_mods = [
            m for m in all_mods
            if m.filename and m.filename.endswith(".java")
        ]

        # Process target commits
        if is_target_commit:
            hist_snapshot = None if skip_historical else _take_hist_snapshot(
                file_last_change, developer_experience,
                developer_changes_by_date, developer_subsystem_experience,
                file_last_commit_hash,
            )

            ctx = _build_commit_context(
                commit, all_mods, java_mods, valid_metrics, helper_functions,
                stylometry_diff_metrics, use_line_cache,
                hist_snapshot, file_authors,
            )

            # Record guard / outlier flags on the result dict (one row per commit).
            all_results.setdefault("full_source_guard_triggered", {})[commit.hash] = int(
                ctx.full_source_guard_triggered
            )
            all_results.setdefault("full_source_guard_skipped_files", {})[commit.hash] = len(
                ctx.skipped_full_source_mods
            )
            all_results.setdefault("full_source_guard_max_file_loc", {})[commit.hash] = ctx.max_file_loc
            all_results.setdefault("large_change_metric_skip", {})[commit.hash] = int(ctx.is_outlier)

            if ctx.full_source_guard_triggered:
                skipped_preview = ", ".join(
                    (mf.new_path or mf.old_path or mf.filename or "<unknown>")
                    for mf in ctx.skipped_full_source_mods[:3]
                )
                logger.warning(
                    "Full-source guard %s: skipping AST/full-source metrics for %s/%s Java files "
                    "(max_file_loc=%s, threshold=%s LOC)%s",
                    commit.hash[:8],
                    len(ctx.skipped_full_source_mods),
                    len(java_mods),
                    ctx.max_file_loc,
                    FULL_SOURCE_GUARD_MAX_LOC,
                    f" | files={skipped_preview}" if skipped_preview else "",
                )

            if ctx.is_outlier:
                logger.warning(
                    f"Outlier commit {commit.hash[:8]}: LA={len(ctx.added_lines)}, "
                    f"LD={len(ctx.deleted_lines)}, NF={len(java_mods)} "
                    f"— skipping non-historical metrics"
                )

            for metric_name in valid_metrics:
                try:
                    val = _dispatch_metric(
                        ctx, metric_name, helper_functions, stylometry_diff_metrics,
                    )
                except Exception:
                    logger.error(
                        f"Error computing {metric_name} for {commit.hash}:\n"
                        f"{traceback.format_exc()}"
                    )
                    val = _default_value(metric_name)
                all_results[metric_name][commit.hash] = val

            processed_targets.add(commit.hash)
            processed += 1
            if verbose and (processed % 50 == 0 or processed == total_commits):
                logger.info(f"Processed {processed}/{total_commits} commits")

            # With --skip-historical we can break immediately after processing
            # all target commits — no need to scan remaining history.
            if skip_historical and processed == total_commits:
                break

        # Update historical state (ALL commits, not just target ones)
        # Skipped entirely when --skip-historical is active.
        if not skip_historical:
            _update_history(
                commit, java_mods,
                file_authors, file_last_change,
                developer_experience, developer_changes_by_date,
                developer_subsystem_experience,
                file_last_commit_hash,
            )

            if processed == total_commits:
                break

    missing_targets = [h for h in target_commit_order if h not in processed_targets]
    if missing_targets:
        preview = ", ".join(missing_targets[:10])
        raise RuntimeError(
            f"Metric traversal processed {processed}/{total_commits} target commits. "
            f"Missing target commits: {preview}"
        )

    # Assemble result DataFrame
    commit_hashes = result_df["commit_hash"].tolist()
    new_cols = {}
    for metric_name, results in all_results.items():
        if metric_name in COMMIT_METADATA_INT_COLUMNS:
            # Metadata flags/counts default to zero for commits not seen.
            new_cols[metric_name] = [int(results.get(h, 0)) for h in commit_hashes]
        else:
            default = _default_value(metric_name)
            new_cols[metric_name] = [
                results[h] if (h in results and results[h] is not None) else default
                for h in commit_hashes
            ]

    new_cols_df = pd.DataFrame(new_cols, index=result_df.index)
    existing_new = [c for c in new_cols_df.columns if c in result_df.columns]
    truly_new    = [c for c in new_cols_df.columns if c not in result_df.columns]

    for col in existing_new:
        result_df[col] = new_cols_df[col].values
    if truly_new:
        result_df = pd.concat([result_df, new_cols_df[truly_new]], axis=1)

    return result_df


# Helper: update historical state after each commit

def _update_history(
    commit, java_mods,
    file_authors, file_last_change,
    developer_experience, developer_changes_by_date,
    developer_subsystem_experience,
    file_last_commit_hash,
):
    # hist snapshot upstream is a shallow copy: each author's list is shared.
    # Safe because lists are only appended AFTER the snapshot is taken.
    if not java_mods:
        return
    author_name = commit.author.name or commit.author.email or "unknown"
    commit_date = commit.committer_date

    subsystems = set()
    for m in java_mods:
        new_p = m.new_path
        old_p = m.old_path
        path = new_p or old_p
        if path:
            file_authors[path].add(author_name)
            file_last_change[path] = commit_date
            file_last_commit_hash[path] = commit.hash
            # Transfer rename history into the current path for NDEV.
            if new_p and old_p and new_p != old_p and old_p in file_authors:
                file_authors[new_p] |= file_authors[old_p]
            subsystems.add(subsystem_name(path))

    # Count this commit once in each touched subsystem, regardless of its file count.
    for subsystem in subsystems:
        developer_subsystem_experience[author_name][subsystem] += 1

    developer_experience[author_name] += 1
    developer_changes_by_date[author_name].append(commit_date)


# Public entry point

def compute_metrics(
    df: pd.DataFrame,
    repo_path: Path,
    metrics: List[str],
    verbose: bool = True,
    use_line_cache: bool = False,
    skip_historical: bool = False,
) -> pd.DataFrame:
    """Compute specified metrics for the given DataFrame.

    Uses optimized single-traversal mode (the only available mode).
    """
    if verbose:
        logger.info(f"Computing {len(metrics)} metrics...")
    return run(
        df.copy(), repo_path, metrics, verbose,
        use_line_cache=use_line_cache,
        skip_historical=skip_historical,
    )


# Metric name validation

def parse_metrics(metrics_str: str) -> List[str]:
    """Parse 'ALL' or a comma-separated list of metric names."""
    if metrics_str.upper() == "ALL":
        return ALL_METRICS_LIST
    metrics = [m.strip() for m in metrics_str.split(",")]
    explicit_metrics = (
        set(ALL_METRICS_LIST)
        | set(HISTORICAL_METRICS)
        | set(SIMPLE_METRICS)
        | set(COMPLEXITY_METRICS)
        | set(COMMENT_METRICS)
        | set(DIFF_EXTENDED)
        | set(INLINE_DISPATCH)
        | set(_JAVA_MODS_HANDLERS)
    )
    invalid = [m for m in metrics if m not in explicit_metrics]
    if invalid:
        logger.warning(f"Unknown metrics (will be skipped): {', '.join(invalid)}")
        metrics = [m for m in metrics if m in explicit_metrics]
    return metrics


# CLI entry point

def load_config(config_path: Path) -> dict:
    with open(config_path, "r") as f:
        return yaml.safe_load(f)


def main():
    parser = argparse.ArgumentParser(
        description="Compute dataset-pipeline metrics for commits",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python compute_metrics.py -i input.csv -r repos/spark -m NS,ND,LT,SEXP
    python compute_metrics.py -i input.csv -r repos/spark -m ALL
    python compute_metrics.py -c config.yaml
        """,
    )
    parser.add_argument("-i", "--input",   type=Path)
    parser.add_argument("-r", "--repo",    type=Path)
    parser.add_argument("-m", "--metrics", type=str)
    parser.add_argument("-o", "--output",  type=Path)
    parser.add_argument("-c", "--config",  type=Path)
    parser.add_argument(
        "--opt", action="store_true",
        help="Pre-compute diff line sets once per commit (LineCache) to avoid "
             "redundant re-extraction inside each _LD/_ALL metric wrapper.",
    )
    parser.add_argument(
        "--skip-historical", action="store_true", dest="skip_historical",
        help="Skip all HISTORICAL_METRICS and skip _update_history() calls. "
             "Allows processing only target commits without traversing full history.",
    )
    args = parser.parse_args()

    config = {}
    if args.config:
        config = load_config(args.config)
        args.input   = args.input   or Path(config.get("input"))
        args.repo    = args.repo    or Path(config.get("repo"))
        args.metrics = args.metrics or config.get("metrics")
        args.output  = args.output  or Path(config.get("output", ""))

    # Error log file
    if args.output:
        error_log_file = args.output.parent / f"{args.output.stem}_errors.log"
    else:
        error_log_file = Path("compute_metrics_errors.log")
    error_handler = logging.FileHandler(error_log_file, mode="w", encoding="utf-8")
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logger.addHandler(error_handler)
    logger.info(f"Error log: {error_log_file}")

    if not args.input or not args.repo or not args.metrics:
        parser.error("Must provide --input, --repo, and --metrics (or use --config)")
    if not args.input.exists():
        parser.error(f"Input file not found: {args.input}")
    if not args.repo.exists():
        parser.error(f"Repository path not found: {args.repo}")

    metrics = parse_metrics(args.metrics)
    if not metrics:
        parser.error("No valid metrics specified")
    logger.info(f"Computing {len(metrics)} metrics")

    try:
        df = pd.read_csv(args.input)
        logger.info(f"Loaded {len(df)} commits from {args.input}")
    except Exception as e:
        logger.error(f"Failed to load input CSV: {e}\n{traceback.format_exc()}")
        sys.exit(1)

    if "commit_hash" not in df.columns:
        parser.error("Input CSV must have 'commit_hash' column")

    if args.opt:
        logger.info("--opt: LineCache enabled (pre-computed line sets per commit)")
    if args.skip_historical:
        logger.info("--skip-historical: historical metrics and history traversal disabled")

    try:
        result_df = compute_metrics(
            df, args.repo, metrics,
            use_line_cache=args.opt,
            skip_historical=args.skip_historical,
        )
    except Exception as e:
        logger.error(f"Fatal error: {e}\n{traceback.format_exc()}")
        sys.exit(1)

    if not args.output:
        args.output = args.input.parent / f"{args.input.stem}_metrics.csv"
    try:
        result_df.to_csv(args.output, index=False)
        logger.info(f"Results saved to {args.output} ({len(result_df.columns)} columns)")
        logger.info(f"Error log: {error_log_file}")
    except Exception as e:
        logger.error(f"Failed to save results: {e}\n{traceback.format_exc()}")
        sys.exit(1)


if __name__ == "__main__":
    main()
