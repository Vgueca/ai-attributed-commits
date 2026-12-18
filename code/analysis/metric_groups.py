#!/usr/bin/env python3
"""Group metrics on a seeded sample without reading attribution labels.

The requested size is the expected number of sampled rows. Rank each column,
compute absolute correlations on shared rows and treat undefined values as zero.
Cut the average-linkage tree at 1 - threshold. This does not impose a minimum
correlation on every pair. The medoid maximises mean absolute correlation
with the other members of the group.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from analysis import settings as S
from analysis.outcome_metrics import metric_columns


def pct_ranks(frame: pd.DataFrame) -> np.ndarray:
    """Percentile ranks per column (average ties), missing values kept."""
    return frame.rank(pct=True).to_numpy(dtype=np.float64)


def pairwise_pearson(x: np.ndarray, min_periods: int = 1000) -> np.ndarray:
    """Pearson correlation between columns over pairwise-complete rows (NaN = missing); pairs with fewer than
    `min_periods` common rows, or with zero variance, get NaN."""
    m = (~np.isnan(x)).astype(np.float64)
    v = np.where(m > 0, x, 0.0)
    n = m.T @ m
    sx = v.T @ m
    sy = sx.T
    sxy = v.T @ v
    sxx = (v * v).T @ m
    syy = sxx.T
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (sxy - sx * sy / n) / np.sqrt((sxx - sx * sx / n) * (syy - sy * sy / n))
    r[n < min_periods] = np.nan
    np.fill_diagonal(r, 1.0)
    return np.clip(r, -1.0, 1.0)


def spearman_abs(frame: pd.DataFrame, min_periods: int = 1000) -> np.ndarray:
    r = np.nan_to_num(np.abs(pairwise_pearson(pct_ranks(frame), min_periods)), nan=0.0)
    np.fill_diagonal(r, 1.0)
    return r


def groups(abs_rho: np.ndarray, threshold: float = 0.7, method: str = "average") -> np.ndarray:
    d = 1.0 - abs_rho
    np.fill_diagonal(d, 0.0)
    d = np.clip((d + d.T) / 2, 0.0, None)
    return fcluster(linkage(squareform(d, checks=False), method=method), t=1.0 - threshold, criterion="distance")


def medoids(abs_rho: np.ndarray, labels: np.ndarray) -> np.ndarray:
    out = np.zeros(len(labels), dtype=bool)
    for g in np.unique(labels):
        idx = np.flatnonzero(labels == g)
        if len(idx) == 1:
            out[idx[0]] = True
            continue
        sub = abs_rho[np.ix_(idx, idx)]
        out[idx[int(np.argmax((sub.sum(axis=1) - 1.0) / (len(idx) - 1)))]] = True
    return out


def sample(corpus: Path, metrics: list[str], n: int, seed: int) -> pd.DataFrame:
    pf = pq.ParquetFile(corpus)
    frac = min(1.0, n / pf.metadata.num_rows)
    rng = np.random.default_rng(seed)
    parts = []
    for batch in pf.iter_batches(columns=metrics, batch_size=20_000):
        b = batch.to_pandas()
        parts.append(b[rng.random(len(b)) < frac].astype("float32"))
    return pd.concat(parts, ignore_index=True)


def group_table(corpus: Path, cfg: dict) -> pd.DataFrame:
    k = "metric_groups."
    metrics = metric_columns(pq.ParquetFile(corpus).schema_arrow.names)
    df = sample(corpus, metrics, S.get(cfg, k + "sample_size"), S.get(cfg, k + "seed"))
    rho = spearman_abs(df, S.get(cfg, k + "min_periods"))
    labels = groups(rho, S.get(cfg, k + "threshold"), S.get(cfg, k + "linkage"))
    return pd.DataFrame({"metric": metrics, "group": labels, "medoid": medoids(rho, labels)})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--settings", type=Path, default=None)
    a = ap.parse_args()
    t = group_table(a.corpus, S.load(a.settings))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    t.to_csv(a.out, index=False)
    print(f"{len(t)} metrics, {t['group'].nunique()} groups")
    return 0


if __name__ == "__main__":
    sys.exit(main())
