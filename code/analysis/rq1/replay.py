"""Recompute RQ1 from the released corpus and archived pairs, without re-running matching.

Run from replication_package/code with python -m analysis.rq1.replay --data DATA.
Replace DATA with the directory containing the companion dataset's corpus.parquet.
The reference tables are read only after the metric records have been computed.
"""
from __future__ import annotations

import argparse
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from statsmodels.stats.multitest import multipletests

from analysis import settings
from analysis.outcome_metrics import metric_columns, outcomes_for
from analysis.rq1 import inference
from analysis.rq1.effects import metric_records
from analysis.rq1.run import runs_from_settings


def records_from_pairs(corpus: Path, folder: Path, profiles: dict[str, str]) -> dict[str, pd.DataFrame]:
    """Read each repository once. A reused control contributes one observation per link."""
    links, computed = {}, {run: [] for run in profiles}
    for run in profiles:
        pairs = pd.read_csv(folder / run / "matched_pairs.csv")
        if pairs.empty or pairs.isna().any().any() or pairs.duplicated(["full_name", "ai_commit"]).any():
            raise ValueError(f"{run}: empty, incomplete or duplicated AI pairs")
        links[run] = dict(tuple(pairs.groupby("full_name", sort=False)))

    with pq.ParquetFile(corpus) as pf:
        metrics = metric_columns(pf.schema_arrow.names)
        outcomes = {run: outcomes_for(profile, metrics) for run, profile in profiles.items()}
        for i in range(pf.num_row_groups):
            projects = pf.read_row_group(i, columns=["project"])["project"].unique()
            if len(projects) != 1:
                raise ValueError("Expected one repository per row group")
            repo = projects[0].as_py()
            runs = [run for run in profiles if repo in links[run]]
            if not runs:
                continue
            cols = list(dict.fromkeys(m for run in runs for m in outcomes[run]))
            rows = pf.read_row_group(i, columns=["commit_hash", *cols], use_threads=False).to_pandas(use_threads=False)
            hashes = pd.Index(rows["commit_hash"])
            for run in runs:
                pairs = links[run].pop(repo)
                ai = hashes.get_indexer(pairs["ai_commit"])
                ct = hashes.get_indexer(pairs["control_commit"])
                if (ai < 0).any() or (ct < 0).any():
                    raise ValueError(f"Unknown commit in {repo} for {run}")
                computed[run].extend({"full_name": repo, **row}
                                     for row in metric_records(rows, ai, ct, outcomes[run]))
    result = {}
    for run, remaining in links.items():
        if remaining:
            raise ValueError(f"{run}: {len(remaining)} repositories absent from corpus")
        # Follow the same CSV round trip as rq1.run before Wilcoxon ranks tied values.
        result[run] = pd.read_csv(StringIO(pd.DataFrame(computed[run]).to_csv(index=False)))
    return result


def compare(actual: pd.DataFrame, path: Path, keys: list[str]) -> None:
    expected = pd.read_csv(path, usecols=actual.columns)
    pd.testing.assert_frame_equal(actual.set_index(keys).sort_index(),
                                  expected[actual.columns].set_index(keys).sort_index(),
                                  check_exact=False, atol=1e-12, rtol=1e-10, obj=path.name)


def intervals(records: pd.DataFrame, iterations: int, seed: int) -> pd.DataFrame:
    """The same repository resampling as inference.bootstrap, in batches, also for the archived mean."""
    rng = np.random.default_rng(seed)
    rows = []
    for metric, group in records.groupby("metric"):
        values = group["cliffs_delta"].dropna().to_numpy(float)
        if len(values) < 3:
            raise ValueError(f"Insufficient repositories for {metric}")
        medians, means = np.empty(iterations), np.empty(iterations)
        for start in range(0, iterations, 1000):
            end = min(start + 1000, iterations)
            samples = values[rng.integers(0, len(values), size=(end - start, len(values)))]
            medians[start:end] = np.median(samples, axis=1)
            means[start:end] = samples.mean(axis=1)
        lo, hi = np.quantile(medians, [.025, .975])
        mean_lo, mean_hi = np.quantile(means, [.025, .975])
        rows.append(dict(metric=metric, n_repos=len(values), median_delta=np.median(values),
                         mean_delta=values.mean(), ci_low_median=lo, ci_high_median=hi,
                         ci_low_mean=mean_lo, ci_high_mean=mean_hi, iterations=iterations,
                         ci_crosses_zero=lo <= 0 <= hi))
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path, help="directory containing corpus.parquet")
    parser.add_argument("--results", type=Path, default=Path(__file__).resolve().parents[3] / "results/rq1",
                        help="directory with the archived RQ1 designs (default: results/rq1 in this package)")
    args = parser.parse_args()
    cfg = settings.load()
    folder = args.results
    by_design = {settings.get(cfg, f"matching.primary_designs.{p}"): p for p in ("P0", "P1")}
    profiles = {r["id"]: by_design[r["design"]] for r in runs_from_settings(cfg)}
    results = records_from_pairs(args.data / "corpus.parquet", folder, profiles)
    for run, records in results.items():
        d = folder / run
        compare(records, d / "metric_records.csv", ["full_name", "metric"])
        tests = inference.tests(records, alpha=settings.get(cfg, "inference.fdr_q"))
        valid = tests["p_wilcoxon"].notna()
        for method, col in [("fdr_by", "q_by"), ("bonferroni", "p_bonferroni")]:
            tests.loc[valid, col] = multipletests(tests.loc[valid, "p_wilcoxon"], method=method)[1]
        compare(tests, d / "statistical_tests.csv", ["metric"])
        ci = intervals(records, settings.get(cfg, "inference.bootstrap_iterations"),
                       settings.get(cfg, "inference.bootstrap_seed"))
        compare(ci, d / "bootstrap_cis.csv", ["metric"])
        print(f"{run}: verified {len(records)} metric records and {len(ci)} intervals", flush=True)


if __name__ == "__main__":
    main()
