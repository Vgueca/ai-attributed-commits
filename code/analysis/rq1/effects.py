"""Compute Cliff's delta for one metric within one repository.

Compare every retained AI value with every retained control value.
Reused controls contribute once per pair. Ties add zero to the numerator.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MIN_PAIRS_PER_METRIC = 5  # Count only pairs with both values present.


def cliffs_delta(x: np.ndarray, y: np.ndarray) -> float:
    """(#x>y − #x<y) / (n·m), in O((n+m) log m)."""
    if x.size == 0 or y.size == 0:
        return float("nan")
    ys = np.sort(y)
    less = np.searchsorted(ys, x, side="left")
    greater = ys.size - np.searchsorted(ys, x, side="right")
    return float((int(less.sum()) - int(greater.sum())) / (x.size * ys.size))


def metric_records(g: pd.DataFrame, t: np.ndarray, c: np.ndarray, outcomes: list[str]) -> list[dict]:
    """One record per outcome metric with at least MIN_PAIRS_PER_METRIC links where both values are finite."""
    out = []
    for m in outcomes:
        x, y = g[m].to_numpy(float)[t], g[m].to_numpy(float)[c]
        ok = np.isfinite(x) & np.isfinite(y)
        if ok.sum() < MIN_PAIRS_PER_METRIC:
            continue
        x, y = x[ok], y[ok]
        out.append({"metric": m, "n_pairs": int(ok.sum()), "cliffs_delta": cliffs_delta(x, y),
                    "ai_median": float(np.median(x)), "non_ai_median": float(np.median(y))})
    return out
