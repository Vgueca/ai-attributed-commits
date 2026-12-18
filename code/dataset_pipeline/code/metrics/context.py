"""Share inputs and cached calculations across metrics for one commit."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

import numpy as np


@dataclass
class CommitContext:
    """Per-commit container of pre-computed inputs and caches.

    See module docstring for the field semantics. The class is mutable by
    convention: only the orchestrator constructs and populates it. Handlers
    are expected to treat it as read-only.
    """

    # Identity
    commit: Any                  # pydriller.Commit
    """The pydriller commit being processed."""

    # File-level data
    all_mods: List[Any]
    """All files modified in the commit (any extension)."""
    java_mods: List[Any]
    """Subset of ``all_mods`` whose filename ends in ``.java``."""
    complexity_java_mods: List[Any]
    """Subset of ``java_mods`` that passed the full-source-guard LOC check.

    Used as the input to complexity metrics so that one oversized file does
    not blow up tree-sitter parse time. May be smaller than ``java_mods`` —
    in which case ``full_source_guard_triggered`` is True.
    """

    # Pre-extracted line lists (all six scopes are eagerly built)
    added_lines: List[str]
    """Added lines across all Java mods, with comments preserved (LA)."""
    deleted_lines: List[str]
    """Deleted lines across all Java mods, with comments preserved (LD)."""
    all_lines: List[str]
    """``[split_sentinel] + added_lines + deleted_lines``.

    The sentinel at index 0 lets ``FunctionMetricsDiff._ALL`` helpers
    recover the LA / LD boundary without extra plumbing.
    """
    added_lines_code: List[str]
    """``added_lines`` with comment-only lines stripped."""
    deleted_lines_code: List[str]
    """``deleted_lines`` with comment-only lines stripped."""
    all_lines_code: List[str]
    """``[split_sentinel_code] + added_lines_code + deleted_lines_code``."""

    # Per-file scalars
    lt_values: List[int]
    """Pre-commit line counts (``len(source_code_before.splitlines())``) per
    Java mod that has source_code_before. Length may be < ``len(java_mods)``
    because newly-added files have no source_code_before."""

    # Outlier / guard flags
    is_outlier: bool
    """True when ``LA + LD > OUTLIER_MAX_LINES`` or ``NF > OUTLIER_MAX_FILES``.

    When True, non-historical metrics return ``NaN`` and the heavy caches
    are not built.
    """
    full_source_guard_triggered: bool
    """True when at least one Java file was excluded from
    ``complexity_java_mods`` by the LOC guard.
    """
    skipped_full_source_mods: List[Any] = field(default_factory=list)
    """Java mods excluded from complexity computation by the LOC guard."""
    max_file_loc: int = 0
    """Largest source-before LOC observed across ``java_mods``."""

    # Historical state snapshot (only set when historical metrics run)
    hist: Optional[Dict[str, Any]] = None
    """Snapshot of accumulated history *before* this commit was applied.

    Contains shallow copies of the four cumulative dicts:
    ``file_last_change``, ``developer_experience``,
    ``developer_changes_by_date``, ``developer_subsystem_experience``.
    ``None`` when ``--skip-historical`` is active.
    """
    file_authors: Optional[Dict[str, Set[str]]] = None
    """Live ``{path: set(author_names)}`` map. Not snapshotted because the
    orchestrator only mutates it AFTER the per-commit metric computation
    completes (so reads are race-free)."""

    # ── Caches (built per commit, only when relevant metrics are requested)
    line_cache: Optional[Dict[str, Any]] = None
    """Pre-extracted line lists, keyed by scope + per-file:
    ``LA_all``/``LD_all``/``ALL_all`` (raw), ``LA_code``/``LD_code``/``ALL_code``
    (stripped), plus ``per_file_added``/``per_file_deleted``/``per_file_all``.
    ``None`` when ``--opt`` (LineCache) is disabled.
    """
    complexity_cache: Optional[Dict[Any, Any]] = None
    """Pre-parsed full-file complexity values keyed by
    ``(file_path, id(helper_func)) -> (val_before, val_after)``. Built once
    per commit so the 5 complexity metrics that share a helper do not each
    re-parse the file. ``None`` when no full-source complexity metric was
    requested, or when the LOC guard left no safe files.
    """
    diff_helper_cache: Optional[Any] = None
    """Lazy cache for diff-helper results. Fills on first access.
    ``None`` when no diff-stylometry metric was requested.
    """

    # Convenience accessors

    def line_set(self, scope: str, code_only: bool = True) -> List[str]:
        """Return the pre-extracted line list for ``scope``.

        Parameters
        ----------
        scope : str
            ``"LA"``, ``"LD"``, or ``"ALL"``.
        code_only : bool, default True
            When True, return the comment-stripped variant. Comment-density
            metrics need the raw lines and should pass ``False``.

        Returns
        -------
        list[str]
            The corresponding pre-extracted list. Empty list if the scope
            yielded nothing.

        Notes
        -----
        For ``"ALL"`` this returns ``added + deleted`` concatenated WITHOUT
        the LA/LD split sentinel. The sentinel-prefixed variant lives in
        ``ctx.all_lines`` / ``ctx.all_lines_code`` and is reserved for
        parser-based metrics (FunctionMetricsDiff._ALL) that need to
        recover the boundary. Inline stylometry metrics never want it.
        """
        if scope == "LA":
            return self.added_lines_code if code_only else self.added_lines
        if scope == "LD":
            return self.deleted_lines_code if code_only else self.deleted_lines
        if scope == "ALL":
            if code_only:
                return self.added_lines_code + self.deleted_lines_code
            return self.added_lines + self.deleted_lines
        raise ValueError(f"Unknown scope: {scope!r}. Valid: LA / LD / ALL")


# Cache builders (run once per commit)
#
# These functions are called by the orchestrator before the per-metric loop
# to amortise expensive parse / tokenise work across multiple metrics that
# share the same helper function or scope.
#
# They keep handlers focused on dispatch and numeric work.


def build_complexity_cache(java_mods: list, helper_functions: dict) -> dict:
    """Pre-compute ``helper(source_before)`` and ``helper(source_after)`` for
    every ``(file, unique_helper_fn)`` pair in this commit.

    Returns a dict keyed by ``(file_path, id(helper_func)) -> (val_before, val_after)``.
    This lets all complexity metrics that share the same helper function
    reuse the already-parsed results instead of re-parsing the full Java
    source each time.
    """
    unique_helpers = {}
    for fn in helper_functions.values():
        if callable(fn):
            unique_helpers[id(fn)] = fn

    cache = {}
    for mf in java_mods:
        file_path = mf.new_path or mf.old_path or ""
        code_before = mf.source_code_before or ""
        code_after = mf.source_code or ""
        before_exists = bool(code_before.strip())
        after_exists = bool(code_after.strip())

        for fn_id, fn in unique_helpers.items():
            val_before = fn(code_before) if before_exists else np.nan
            val_after = fn(code_after) if after_exists else np.nan
            cache[(file_path, fn_id)] = (val_before, val_after)

    return cache


class _LazyDiffCache(dict):
    """``dict`` subclass that carries line-set context for lazy helper-result caching.

    Used by ``handlers/stylometry_diff.py`` to memoise the result of a helper
    on its scope-specific line list. Entries are filled on first access:

      ``cache[(id(helper_func), "flat",     scope)]   -> helper_func(flat_lines)``
      ``cache[(id(helper_func), "per_file", scope)]   -> [helper_func(fl) for fl in files]``

    where ``scope`` is ``"LA"``/``"LD"``/``"ALL"`` for flat entries and
    ``"added"``/``"deleted"``/``"all"`` for per-file entries.
    """

    def __init__(self, flat_scope_map: dict, per_file_map: dict):
        super().__init__()
        self._flat = flat_scope_map
        self._pf = per_file_map

    def get_flat(self, fn_id, flat_scope, helper_func):
        """Return cached ``helper_func(flat_lines)``, filling on first call."""
        key = (fn_id, "flat", flat_scope)
        if key not in self:
            lines = self._flat.get(flat_scope, [])
            self[key] = helper_func(lines) if lines else []
        return self[key]

    def get_per_file(self, fn_id, pf_scope, helper_func):
        """Return cached ``[helper_func(fl) for fl in files]``, filling on first call."""
        key = (fn_id, "per_file", pf_scope)
        if key not in self:
            files = self._pf.get(pf_scope, [])
            self[key] = [helper_func(fl) for fl in files if fl]
        return self[key]


def build_diff_helper_cache(
    helper_functions: dict,
    metric_names: list,
    added_lines: list,
    deleted_lines: list,
    all_lines: list,
    line_cache: Optional[dict],
    java_mods: Optional[list] = None,
) -> _LazyDiffCache:
    """Create a lazy-fill cache for diff-helper results.

    Per-file lines come from ``line_cache`` when ``--opt`` is active;
    otherwise they are recomputed from ``java_mods`` so per-file
    ``Std``/``Max``/``Min`` metrics receive file-level partitions.
    """
    flat_scope_map = {
        "LA": added_lines,
        "LD": deleted_lines,
        "ALL": all_lines,
    }
    if line_cache is not None:
        per_file_map = {
            "added": line_cache.get("per_file_added", []),
            "deleted": line_cache.get("per_file_deleted", []),
            "all": line_cache.get("per_file_all", []),
        }
    elif java_mods is not None:
        from utils.diff_utils import _get_lines_per_file
        per_file_map = {
            "added": _get_lines_per_file(java_mods, "added"),
            "deleted": _get_lines_per_file(java_mods, "deleted"),
            "all": _get_lines_per_file(java_mods, "all"),
        }
    else:
        per_file_map = {"added": [], "deleted": [], "all": []}

    return _LazyDiffCache(flat_scope_map, per_file_map)


__all__ = [
    "CommitContext",
    "build_complexity_cache",
    "build_diff_helper_cache",
    "_LazyDiffCache",
]
