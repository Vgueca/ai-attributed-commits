"""Summarise repository deltas with Wilcoxon tests and bootstrap intervals.

Require at least five repositories and three nonzero deltas per test.
Use the exact method for up to 50 nonzero deltas without ties. Otherwise
use a normal approximation without continuity correction. Adjust p-values
within each design using Benjamini–Hochberg.
"""
from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
from scipy.stats import wilcoxon
from statsmodels.stats.multitest import multipletests

MIN_N_REPOS = 5
MIN_NONZERO = 3
_WILCOXON_METHOD = "method" if "method" in inspect.signature(wilcoxon).parameters else "mode"


EXACT_MAX_N = 50


def wilcoxon_p(deltas: np.ndarray) -> float:
    nonzero = deltas[deltas != 0]
    if nonzero.size < MIN_NONZERO:
        return float("nan")
    ties = np.unique(np.abs(nonzero)).size < nonzero.size
    method = "exact" if nonzero.size <= EXACT_MAX_N and not ties else "approx"
    try:
        return float(wilcoxon(nonzero, alternative="two-sided", zero_method="wilcox", correction=False,
                              **{_WILCOXON_METHOD: method}).pvalue)
    except ValueError:
        return float("nan")


def tests(records: pd.DataFrame, alpha: float = 0.05) -> pd.DataFrame:
    """One row per metric: median δ, counts of positive, negative and zero δs, Wilcoxon p, BH q and its flag at
    alpha."""
    rows = []
    for metric, grp in records.groupby("metric"):
        d = pd.to_numeric(grp["cliffs_delta"], errors="coerce").dropna().to_numpy()
        rows.append({"metric": metric, "n_repos": int(d.size),
                     "median_delta": float(np.median(d)) if d.size else float("nan"),
                     "n_positive": int((d > 0).sum()), "n_negative": int((d < 0).sum()), "n_zero": int((d == 0).sum()),
                     "p_wilcoxon": wilcoxon_p(d) if d.size >= MIN_N_REPOS else float("nan")})
    out = pd.DataFrame(rows, columns=["metric", "n_repos", "median_delta", "n_positive", "n_negative", "n_zero",
                                      "p_wilcoxon"])
    out["q_bh"] = np.nan
    out["significant_bh"] = False
    valid = out["p_wilcoxon"].notna()
    if valid.any():
        rej, q, _, _ = multipletests(out.loc[valid, "p_wilcoxon"].to_numpy(float), alpha=alpha, method="fdr_bh")
        out.loc[valid, "q_bh"] = q
        out.loc[valid, "significant_bh"] = rej
    return out.sort_values("p_wilcoxon", na_position="last").reset_index(drop=True)


def bootstrap(records: pd.DataFrame, iterations: int, seed: int, alpha: float = 0.05) -> pd.DataFrame:
    """Percentile interval of the median δ, resampling repositories (one generator, metrics in name order)."""
    rng = np.random.default_rng(seed)
    rows = []
    for metric, grp in records.groupby("metric"):
        d = grp["cliffs_delta"].astype(float).dropna().to_numpy()
        row = {"metric": metric, "n_repos": int(d.size), "median_delta": float(np.median(d)) if d.size else float("nan")}
        if d.size < 3:
            rows.append({**row, "ci_low_median": np.nan, "ci_high_median": np.nan, "iterations": 0})
            continue
        med = np.empty(iterations)
        for i in range(iterations):
            med[i] = np.median(d[rng.integers(0, d.size, size=d.size)])
        rows.append({**row, "ci_low_median": float(np.quantile(med, alpha / 2)),
                     "ci_high_median": float(np.quantile(med, 1 - alpha / 2)), "iterations": int(iterations)})
    out = pd.DataFrame(rows)
    if len(out):
        out["ci_crosses_zero"] = (out["ci_low_median"] <= 0) & (out["ci_high_median"] >= 0)
    return out
