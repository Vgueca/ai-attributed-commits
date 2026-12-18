#!/usr/bin/env python3
"""Measure size and diffusion from Java modifications. Java shares use all files as the denominator."""
from pathlib import Path

from git_paths import subsystem_name
import numpy as np

from context import CommitContext


_SIMPLE_ALIASES = {
    "Entropy_added_only": "Entropy_LA",
    "Entropy_deleted_only": "Entropy_LD",
    "ChurnperFile": "ChurnPerFile",
    "LAperFILE": "LAPerFile",
    "LAratio": "LARatio",
    "LDperFILE": "LDPerFile",
    "LDratio": "LDRatio",
    "NSperFile": "NSPerFile",
    "NF_added_only": "NF_LA",
    "NF_deleted_only": "NF_LD",
    "NDperFile": "NDPerFile",
    "NDAvgDepth": "AvgDirectoryDepth",
    "maxLT": "MaxLT",
    "minLT": "MinLT",
}


def compute_simple(ctx: CommitContext, metric_name: str) -> float:
    """Return the value of a single simple metric for one commit.

    Parameters
    ----------
    ctx : CommitContext
        Per-commit container. Reads ``ctx.commit``, ``ctx.java_mods``,
        ``ctx.lt_values``, and ``ctx.all_mods`` (used by JavaFilesProportion
        and JavaLinesProportion).
    metric_name : str
        Name of the metric to compute.

    Returns
    -------
    float
        Computed metric value.
    """
    commit = ctx.commit
    metric_name = _SIMPLE_ALIASES.get(metric_name, metric_name)
    java_mods = ctx.java_mods
    lt_values = ctx.lt_values
    all_mods = ctx.all_mods if ctx.all_mods is not None else java_mods
    if metric_name == "NS":
        subsystems = _get_subsystems(java_mods)
        return float(len(subsystems)) if subsystems else 0.0

    elif metric_name == "ND":
        directories = _get_directories(java_mods)
        return float(len(directories)) if directories else 0.0

    elif metric_name == "NF":
        return float(len(java_mods))

    elif metric_name == "Entropy":
        # Normalise entropy over files with positive churn.
        loc = [m.added_lines + m.deleted_lines for m in java_mods if m.added_lines + m.deleted_lines > 0]
        total = sum(loc)
        n = len(loc)
        if total == 0 or n <= 1:
            return 0.0
        h = -sum((c/total) * np.log2(c/total) for c in loc)
        return float(h / np.log2(n))

    elif metric_name == "LA":
        return float(sum(m.added_lines for m in java_mods))

    elif metric_name == "LD":
        return float(sum(m.deleted_lines for m in java_mods))

    elif metric_name == "LT":
        lt = 0
        for m in java_mods:
            if m.source_code_before:
                lt += len((m.source_code_before or "").splitlines())
        return float(lt)

    elif metric_name == "Churn":
        return float(sum(m.added_lines + m.deleted_lines for m in java_mods))

    elif metric_name == "Entropy_LA":
        la_per_file = [m.added_lines for m in java_mods if m.added_lines > 0]
        total = sum(la_per_file)
        n = len(la_per_file)
        if total == 0 or n <= 1:
            return 0.0
        h = -sum((c/total) * np.log2(c/total) for c in la_per_file)
        return float(h / np.log2(n))

    elif metric_name == "Entropy_LD":
        ld_per_file = [m.deleted_lines for m in java_mods if m.deleted_lines > 0]
        total = sum(ld_per_file)
        n = len(ld_per_file)
        if total == 0 or n <= 1:
            return 0.0
        h = -sum((c/total) * np.log2(c/total) for c in ld_per_file)
        return float(h / np.log2(n))

    elif metric_name == "ChurnPerFile":
        return _mean(_churn_per_file(java_mods))

    elif metric_name == "LAPerFile":
        return _mean(_la_per_file(java_mods))

    elif metric_name == "LARatio":
        la = sum(m.added_lines for m in java_mods)
        ld = sum(m.deleted_lines for m in java_mods)
        total = la + ld
        return float(la / total) if total else 0.0

    elif metric_name == "LDPerFile":
        return _mean(_ld_per_file(java_mods))

    elif metric_name == "LDRatio":
        la = sum(m.added_lines for m in java_mods)
        ld = sum(m.deleted_lines for m in java_mods)
        total = la + ld
        return float(ld / total) if total else 0.0

    elif metric_name == "NET":
        la = sum(m.added_lines for m in java_mods)
        ld = sum(m.deleted_lines for m in java_mods)
        return float(la - ld)

    elif metric_name == "NSPerFile":
        nf = len(java_mods)
        subsystems = _get_subsystems(java_mods)
        return float(len(subsystems) / nf) if nf else 0.0

    elif metric_name == "NSEntropy":
        # Here the weights are file counts per subsystem.
        subsystem_counts = {}
        for m in java_mods:
            path = m.new_path or m.old_path
            if path:
                ss = subsystem_name(path)
                subsystem_counts[ss] = subsystem_counts.get(ss, 0) + 1
        counts = list(subsystem_counts.values())
        total = sum(counts)
        n = len(counts)
        if total == 0 or n <= 1:
            return 0.0
        h = -sum((c/total) * np.log2(c/total) for c in counts)
        return float(h / np.log2(n))

    elif metric_name == "NF_LA":
        return float(sum(1 for m in java_mods if m.added_lines > 0))

    elif metric_name == "NF_LD":
        return float(sum(1 for m in java_mods if m.deleted_lines > 0))

    elif metric_name == "NewFiles":
        return float(sum(
            1 for m in java_mods
            if getattr(m, "change_type", None) is not None and m.change_type.name == "ADD"
        ))

    elif metric_name == "DeletedFiles":
        return float(sum(
            1 for m in java_mods
            if getattr(m, "change_type", None) is not None and m.change_type.name == "DELETE"
        ))

    elif metric_name == "NDPerFile":
        nf = len(java_mods)
        directories = _get_directories(java_mods)
        return float(len(directories) / nf) if nf else 0.0

    elif metric_name in ("AvgDirectoryDepth", "MaxDirectoryDepth", "MinDirectoryDepth", "StdDirectoryDepth"):
        depths = _directory_depths(java_mods)
        return _summary(depths, _strip_suffix(metric_name, "DirectoryDepth"))

    elif metric_name in ("MaxLT", "MinLT", "AvgLT", "StdLT"):
        if metric_name == "MaxLT":
            return float(max(lt_values)) if lt_values else 0.0
        elif metric_name == "MinLT":
            return float(min(lt_values)) if lt_values else 0.0
        elif metric_name == "AvgLT":
            return float(np.mean(lt_values)) if lt_values else 0.0
        else:  # StdLT
            return float(np.std(lt_values, ddof=0)) if len(lt_values) > 1 else 0.0

    elif metric_name in ("MaxLAPerFile", "MinLAPerFile", "StdLAPerFile"):
        return _summary(_la_per_file(java_mods), _strip_suffix(metric_name, "LAPerFile"))

    elif metric_name in ("MaxLDPerFile", "MinLDPerFile", "StdLDPerFile"):
        return _summary(_ld_per_file(java_mods), _strip_suffix(metric_name, "LDPerFile"))

    elif metric_name in ("MaxChurnPerFile", "MinChurnPerFile", "StdChurnPerFile"):
        return _summary(_churn_per_file(java_mods), _strip_suffix(metric_name, "ChurnPerFile"))

    elif metric_name in ("AvgNETPerFile", "MaxNETPerFile", "MinNETPerFile", "StdNETPerFile"):
        return _summary(_net_per_file(java_mods), _strip_suffix(metric_name, "NETPerFile"))

    elif metric_name == "JavaFilesProportion":
        total = len(all_mods)
        return float(len(java_mods) / total) if total else 0.0

    elif metric_name == "JavaLinesProportion":
        java_lines = sum(m.added_lines + m.deleted_lines for m in java_mods)
        all_lines = sum(m.added_lines + m.deleted_lines for m in all_mods)
        return float(java_lines / all_lines) if all_lines else 0.0

    raise ValueError(f"Unknown simple metric: {metric_name}")


def _get_subsystems(java_mods):
    """Return distinct top-level directories, using "root" for files without a parent directory."""
    subsystems = set()
    for m in java_mods:
        path = m.new_path or m.old_path
        if path:
            subsystems.add(subsystem_name(path))
    return subsystems


def _get_directories(java_mods):
    """Return distinct parent paths. Files in the repository root share the directory "."."""
    directories = set()
    for m in java_mods:
        path = m.new_path or m.old_path
        if path:
            dir_path = str(Path(path).parent)
            directories.add(dir_path if dir_path else ".")
    return directories


def _la_per_file(java_mods):
    return [m.added_lines for m in java_mods]


def _ld_per_file(java_mods):
    return [m.deleted_lines for m in java_mods]


def _churn_per_file(java_mods):
    return [m.added_lines + m.deleted_lines for m in java_mods]


def _net_per_file(java_mods):
    return [m.added_lines - m.deleted_lines for m in java_mods]


def _directory_depths(java_mods):
    depths = []
    for m in java_mods:
        path = m.new_path or m.old_path
        if path:
            depths.append(len(Path(path).parent.parts))
    return depths


def _mean(values):
    return float(np.mean(values)) if values else 0.0


def _summary(values, kind):
    if not values:
        return 0.0
    if kind == "Avg":
        return float(np.mean(values))
    if kind == "Std":
        return float(np.std(values, ddof=0)) if len(values) > 1 else 0.0
    if kind == "Max":
        return float(max(values))
    if kind == "Min":
        return float(min(values))
    raise ValueError(f"Unknown summary kind: {kind}")


def _strip_suffix(value, suffix):
    return value[:-len(suffix)] if value.endswith(suffix) else value
