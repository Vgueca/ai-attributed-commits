#!/usr/bin/env python3
"""Predict attribution with and without author overlap for RQ2.

prepare builds the pairs, features, folds and job list. fit runs the selected
jobs and saves held-out scores. summarize checks that the jobs are complete
before reporting AUROC by model, feature set and repository.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from analysis import settings as S
from analysis.outcome_metrics import metric_columns
from analysis.rq2 import evaluate as E
from analysis.rq2.folds import outer_folds
from analysis.rq2.pairs import build_pairs, features, matrices

EVALUATIONS = ("author_overlap", "author_disjoint")
RQ2_KEYS = ("seed", "min_unique_pairs", "folds", "repeats", "inner_folds", "fold_metric_groups", "grid", "models",
            "drop_refits")


def rq2_settings(cfg: dict) -> dict:
    r = {k: S.get(cfg, f"rq2.{k}") for k in RQ2_KEYS}
    r["fold_metric_groups"] = {**r["fold_metric_groups"], "threshold": S.get(cfg, "metric_groups.threshold"),
                               "linkage": S.get(cfg, "metric_groups.linkage")}
    return r


def jobs(r: dict) -> pd.DataFrame:
    rows = []
    for evaluation in EVALUATIONS:
        for rep in range(r["repeats"]):
            spec = [("identity", "none")] + [(m, fs) for m, sets in r["models"].items() for fs in sets]
            if evaluation == "author_disjoint":
                spec += [(m, f"all_minus_{f}") for m in r["drop_refits"] for f in E.FAMILIES]
            rows += [{"evaluation": evaluation, "repeat": rep, "model": model, "feature_set": fs} for model, fs in spec]
    out = pd.DataFrame(rows)
    out.insert(0, "job", range(len(out)))
    return out


def persons_table(corpus: Path, persons: Path | None) -> pd.DataFrame:
    cols = ["full_name", "commit_hash", "person_loose", "principal_loose"]
    if persons:
        per = pd.read_parquet(persons, columns=cols)
    else:
        names = pq.ParquetFile(corpus).schema_arrow.names
        if not {"person_loose", "principal_loose"} <= set(names):
            raise SystemExit("RQ2 needs loose persons (corpus columns or --persons)")
        per = pq.read_table(corpus, columns=["project", "commit_hash", "person_loose", "principal_loose"]).to_pandas()
        per = per.rename(columns={"project": "full_name"})
    return per.assign(commit_hash=per["commit_hash"].astype(str).str.lower())


def prepare(a, cfg: dict, r: dict) -> int:
    design = S.get(cfg, "matching.primary_designs.P0")
    pairs = build_pairs(a.rq1, design, r, persons_table(a.corpus, a.persons))
    metrics = metric_columns(pq.ParquetFile(a.corpus).schema_arrow.names)
    feats = features(a.corpus, pairs, metrics)
    a.out.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(a.out / "pairs.parquet", index=False)
    feats.to_parquet(a.out / "features.parquet", index=False)
    folds = [pd.DataFrame({"evaluation": e, "repeat": rep, "pair_index": np.arange(len(pairs)),
                           "fold": outer_folds(pairs, e, rep, r["folds"], r["seed"])})
             for e in EVALUATIONS for rep in range(r["repeats"])]
    pd.concat(folds, ignore_index=True).to_parquet(a.out / "folds.parquet", index=False)
    jt = jobs(r)
    jt.to_csv(a.out / "jobs.csv", index=False)
    print(f"{len(pairs)} pairs in {pairs['full_name'].nunique()} repositories; {len(jt)} jobs")
    return 0


def job_ids(spec: str | None, known: list[int]) -> list[int]:
    """The job ids of `spec` (all, 5, 0-99 or 0-9,20-29) that are in the jobs table."""
    if not spec or spec == "all":
        return list(known)
    out = []
    for part in spec.split(","):
        lo, _, hi = part.partition("-")
        out += list(range(int(lo), int(hi or lo) + 1))
    return [j for j in out if j in set(known)]


def fit(a, cfg: dict, r: dict) -> int:
    jt = pd.read_csv(a.out / "jobs.csv").set_index("job", drop=False)
    pairs = pd.read_parquet(a.out / "pairs.parquet")
    feats = pd.read_parquet(a.out / "features.parquet")
    folds = pd.read_parquet(a.out / "folds.parquet")
    metrics = [c for c in feats.columns if c not in ("full_name", "commit_hash")]
    sets = E.feature_sets(metrics)
    xa, xc = matrices(pairs, feats, metrics)
    (a.out / "scores").mkdir(exist_ok=True)
    for j in job_ids(a.jobs, jt.index.tolist()):
        job = jt.loc[j]
        out = a.out / "scores" / f"{j}.parquet"
        if out.is_file() and out.with_suffix(".json").is_file():
            continue
        t0 = time.time()
        f = folds[(folds["evaluation"] == job["evaluation"]) & (folds["repeat"] == job["repeat"])].sort_values("pair_index")
        res = E.oof_scores(pairs, xa, xc, f["fold"].to_numpy(), sets.get(job["feature_set"], []), job["model"],
                           int(job["repeat"]), r)
        (a.out / "scores" / f"{j}.json").write_text(json.dumps({"params": res["params"], "seconds": round(time.time() - t0, 1)},
                                                               default=str))
        pd.DataFrame({"pair_index": np.arange(len(pairs)), "s_ai": res["s_ai"], "s_ct": res["s_ct"]}).to_parquet(out, index=False)
        print(f"job {j} {job['evaluation']} r{job['repeat']} {job['model']} {job['feature_set']}: {time.time() - t0:.0f}s",
              flush=True)
    return 0


def summarize(a, cfg: dict, r: dict) -> int:
    B, seed = S.get(cfg, "inference.bootstrap_iterations"), S.get(cfg, "inference.bootstrap_seed")
    jt = pd.read_csv(a.out / "jobs.csv")
    if not jt.sort_values("job").reset_index(drop=True).equals(jobs(r)):
        raise SystemExit("jobs.csv differs from the schedule for the current settings. Check the prepare step.")
    missing = [j for j in jt["job"] if any(not (a.out / "scores" / f"{j}.{ext}").is_file()
                                           for ext in ("json", "parquet"))]
    if missing:
        raise SystemExit(f"{len(missing)} incomplete jobs. First missing IDs: {missing[:10]}. Run fit before summarize.")
    pairs = pd.read_parquet(a.out / "pairs.parquet")
    rows, repo_rows = [], []
    key = ["evaluation", "model", "feature_set"]
    for k, grp in jt.groupby(key, sort=False):
        per_repeat = []
        for _, job in grp.iterrows():
            f = a.out / "scores" / f"{job['job']}.parquet"
            s = pd.read_parquet(f)
            if not np.array_equal(s["pair_index"].to_numpy(), np.arange(len(pairs))):
                raise SystemExit(f"Missing, duplicate or out-of-order pairs in {f.name}")
            if not np.isfinite(s[["s_ai", "s_ct"]].to_numpy(dtype=float)).all():
                raise SystemExit(f"Nonfinite scores in {f.name}")
            rep = E.per_repository(pairs, s["s_ai"].to_numpy(), s["s_ct"].to_numpy()).assign(repeat=job["repeat"])
            per_repeat.append(rep)
            rows.append({**dict(zip(key, k)), "repeat": str(job["repeat"]), **E.measures(rep, B, seed),
                         "params": json.dumps(json.loads((a.out / "scores" / f"{job['job']}.json").read_text())["params"])})
        if len(per_repeat) > 1:
            mean = pd.concat(per_repeat, ignore_index=True).groupby("full_name").agg(
                pairs=("pairs", "first"), auroc=("auroc", "mean")).reset_index()
            rows.append({**dict(zip(key, k)), "repeat": "mean", **E.measures(mean, B, seed), "params": ""})
            repo_rows.append(mean.assign(**dict(zip(key, k))))
        elif per_repeat:
            repo_rows.append(per_repeat[0].drop(columns="repeat").assign(**dict(zip(key, k))))
    out = pd.DataFrame(rows)
    drop = out["feature_set"].str.startswith("all_minus_")
    out[~drop].to_csv(a.out / "rq2_summary.csv", index=False)
    out[drop].to_csv(a.out / "rq2_drop_refits.csv", index=False)
    if repo_rows:
        pd.concat(repo_rows, ignore_index=True).to_csv(a.out / "rq2_repositories.csv", index=False)
    cols = ["evaluation", "model", "feature_set", "repeat", "auroc_macro", "auroc_ci95_low", "auroc_ci95_high"]
    print(out[~drop][cols].to_string(index=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    for name in ("prepare", "fit", "summarize"):
        s = sub.add_parser(name)
        s.add_argument("--out", type=Path, required=True)
        s.add_argument("--settings", type=Path, default=None)
        if name == "prepare":
            s.add_argument("--rq1", type=Path, required=True)
            s.add_argument("--corpus", type=Path, required=True)
            s.add_argument("--persons", type=Path, default=None, help="persons.parquet when the corpus has no person columns")
        if name == "fit":
            s.add_argument("--jobs", default=None, help="job ids: all, 5, 0-99 or 0-9,20-29")
    a = ap.parse_args()
    cfg = S.load(a.settings)
    r = rq2_settings(cfg)
    return {"prepare": prepare, "fit": fit, "summarize": summarize}[a.step](a, cfg, r)


if __name__ == "__main__":
    sys.exit(main())
