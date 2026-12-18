#!/usr/bin/env python3
"""Compute prior experience and file history before the current commit updates either record."""
import numpy as np

from context import CommitContext
from git_paths import subsystem_name


_HISTORICAL_ALIASES = {
    "normREXP": "NormREXP",
    "maxAGE": "MaxAGE",
    "minAGE": "MinAGE",
    "maxNDEV": "MaxNDEVPerFile",
    "minNDEV": "MinNDEVPerFile",
    "StdNDEV": "StdNDEVPerFile",
    "maxSEXP": "MaxSEXPPerSubsystem",
    "minSEXP": "MinSEXPPerSubsystem",
    "StdSEXP": "StdSEXPPerSubsystem",
}


def compute_historical(ctx: CommitContext, metric_name: str) -> float:
    """Read the author and file histories as they stood before this commit."""
    metric_name = _HISTORICAL_ALIASES.get(metric_name, metric_name)

    commit = ctx.commit
    java_mods = ctx.java_mods
    hist = ctx.hist
    file_authors = ctx.file_authors

    dev = commit.author.name or commit.author.email or "unknown"

    if metric_name == "EXP":
        return float(hist["developer_experience"].get(dev, 0))

    elif metric_name == "REXP":
        return float(_calculate_rexp(commit, hist, dev))

    elif metric_name == "NormREXP":
        exp_val = hist["developer_experience"].get(dev, 0)
        rexp_val = _calculate_rexp(commit, hist, dev)
        return float(rexp_val / max(exp_val, 1))

    elif metric_name == "SEXP":
        dev_subsystem_exp = hist["developer_subsystem_experience"].get(dev, {})
        subsystems_in_commit = _get_subsystems(java_mods)
        if subsystems_in_commit:
            exp_values = [dev_subsystem_exp.get(s, 0) for s in subsystems_in_commit]
            return float(np.sum(exp_values))
        return 0.0

    elif metric_name == "AGE":
        age_values = _get_age_values(java_mods, commit, hist)
        return float(np.mean(age_values)) if age_values else 0.0

    elif metric_name == "NUC":
        # A previous commit can be the last change for several files. Count it once.
        file_last_commit_hash = hist.get("file_last_commit_hash", {})
        prior_commits = set()
        for m in java_mods:
            path = _path_for_history(m, file_last_commit_hash)
            if path:
                prior_commits.add(file_last_commit_hash[path])
        return float(len(prior_commits))

    elif metric_name == "NDEV":
        authors_before = set()
        for m in java_mods:
            path = _path_for_history(m, file_authors)
            if path:
                authors_before |= file_authors[path]
        return float(len(authors_before))

    elif metric_name in ("MaxAGE", "MinAGE", "StdAGE"):
        age_values = _get_age_values(java_mods, commit, hist)
        return _summary(age_values, metric_name[:-3] if metric_name.endswith("AGE") else metric_name)

    elif metric_name in (
        "AvgNDEVPerFile", "MaxNDEVPerFile",
        "MinNDEVPerFile", "StdNDEVPerFile",
    ):
        return _summary(
            _get_per_file_ndev_values(java_mods, file_authors),
            metric_name.replace("NDEVPerFile", ""),
        )

    elif metric_name in (
        "AvgSEXPPerSubsystem", "MaxSEXPPerSubsystem",
        "MinSEXPPerSubsystem", "StdSEXPPerSubsystem",
    ):
        dev_subsystem_exp = hist["developer_subsystem_experience"].get(dev, {})
        return _summary(
            _get_per_subsystem_sexp_values(java_mods, dev_subsystem_exp),
            metric_name.replace("SEXPPerSubsystem", ""),
        )

    raise ValueError(f"Unknown historical metric: {metric_name}")


def _path_for_history(m, hist_dict):
    """Look up the current path first and fall back to the previous path on renames."""
    new_p = m.new_path
    old_p = m.old_path
    if new_p and new_p in hist_dict:
        return new_p
    if old_p and old_p != new_p and old_p in hist_dict:
        return old_p
    return None


def _calculate_rexp(commit, hist, dev):
    """Weight prior Java commits by 1 / (1 + whole years since the commit).
    Clamp negative ages to zero when timestamps are out of order.
    """
    dev_changes = hist["developer_changes_by_date"].get(dev, [])
    rexp = 0.0
    for d in dev_changes:
        days = max(0, (commit.committer_date - d).days)
        years = days // 365.25
        rexp += 1.0 / (1.0 + years)
    return rexp


def _get_subsystems(java_mods):
    """Return set of subsystem names (first path component) for modified files."""
    subsystems = set()
    for m in java_mods:
        path = m.new_path or m.old_path
        if path:
            subsystems.add(subsystem_name(path))
    return subsystems


def _get_age_values(java_mods, commit, hist):
    """Return signed ages in whole days for files with a previous change."""
    age_values = []
    file_last_change = hist["file_last_change"]
    for m in java_mods:
        path = _path_for_history(m, file_last_change)
        if path:
            age_days = (commit.committer_date - file_last_change[path]).days
            age_values.append(age_days)
    return age_values


def _get_per_file_ndev_values(java_mods, file_authors):
    """Return per-file prior-author counts, using 0 for files with no history."""
    per_file_ndev = []
    for m in java_mods:
        path = _path_for_history(m, file_authors)
        if path is not None:
            per_file_ndev.append(len(file_authors[path]))
        elif m.new_path or m.old_path:
            per_file_ndev.append(0)
    return per_file_ndev


def _get_per_subsystem_sexp_values(java_mods, dev_subsystem_exp):
    """Return developer experience values for each subsystem touched."""
    subsystems_in_commit = _get_subsystems(java_mods)
    return [dev_subsystem_exp.get(s, 0) for s in subsystems_in_commit]


def _summary(values, kind):
    if not values:
        return 0.0
    if kind == "Avg":
        return float(np.mean(values))
    if kind == "Max":
        return float(max(values))
    if kind == "Min":
        return float(min(values))
    if kind == "Std":
        return float(np.std(values, ddof=0)) if len(values) > 1 else 0.0
    raise ValueError(f"Unknown historical summary kind: {kind}")
