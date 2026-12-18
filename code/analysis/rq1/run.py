#!/usr/bin/env python3
"""Match commits and compare metrics within each repository for RQ1.

Use --exclusions to remove commits before matching and --designs to select
runs. By default, run both primary designs and their same-author variants.
Each run writes sample diagnostics, pairs, metric records and estimates.
Only accepted repositories contribute to the summary.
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
from analysis.matching.corpus import iter_repos
from analysis.matching.designs import enumerate_designs
from analysis.matching.diagnostics import COVARIATE_COLUMNS, run_design_on_repo
from analysis.outcome_metrics import metric_columns, outcomes_for, question_for
from analysis.rq1 import inference
from analysis.rq1.effects import metric_records

SAMPLE_FIELDS = ("status", "n_ai_all", "n_ai_usable", "n_ai_matched", "n_sets", "n_links", "n_controls_used",
                 "ess_controls", "reuse_max", "max_asmd_own", "max_asmd_own_raw_churn", "dday_mean")
RECORD_FIELDS = ["full_name", "metric", "n_pairs", "cliffs_delta", "ai_median", "non_ai_median"]


def runs_from_settings(cfg: dict) -> list[dict]:
    """The primary design of P0 and P1, and the same-author version of each."""
    primaries = [S.get(cfg, f"matching.primary_designs.{p}") for p in ("P0", "P1")]
    runs = [{"id": d, "design": d, "role": "primary", "same_author": False} for d in primaries]
    runs += [{"id": f"{d}__same_author", "design": d, "role": "same author", "same_author": True} for d in primaries]
    return runs


def person_codes(g: pd.DataFrame, persons: dict | None, repo: str) -> np.ndarray:
    """Same-author codes: the AI side uses the strict principal, the control side the strict person; an unknown
    principal gets a code that matches no control."""
    if "person_strict" in g.columns:
        per = g[["commit_hash", "person_strict", "principal_strict"]]
    else:
        if persons is None:
            raise SystemExit("same-author designs need persons (corpus columns or --persons)")
        per = g[["commit_hash"]].merge(persons.get(repo, pd.DataFrame(columns=["commit_hash", "person_strict",
                                                                         "principal_strict"])), on="commit_hash", how="left")
        if per["person_strict"].isna().any():
            raise SystemExit(f"{repo}: {int(per['person_strict'].isna().sum())} commits without a person")
    ai = (g["arm"].astype(str) == "ai").to_numpy()
    code = np.where(ai, per["principal_strict"].to_numpy(), per["person_strict"].to_numpy()).astype(np.int64)
    unknown = code < 0
    code[unknown] = -2 - np.flatnonzero(unknown)
    return code


def acceptance(cfg: dict) -> dict:
    a = "matching.acceptance."
    return {"max_asmd": S.get(cfg, a + "max_asmd"), "min_ess": S.get(cfg, a + "min_control_ess"),
            "min_matched": S.get(cfg, a + "min_matched_ai_commits")}


def accepted(rec: dict, v: dict) -> bool:
    return bool(rec.get("status") == "ok" and rec.get("max_asmd_own", np.inf) <= v["max_asmd"]
                and (rec.get("ess_controls") or 0) >= v["min_ess"] and (rec.get("n_ai_matched") or 0) >= v["min_matched"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--settings", type=Path, default=None)
    ap.add_argument("--designs", nargs="*", default=None, help="a subset of the run ids")
    ap.add_argument("--repos", nargs="*", default=None)
    ap.add_argument("--persons", type=Path, default=None, help="persons.parquet when the corpus has no person columns")
    ap.add_argument("--exclusions", type=Path, nargs="+", default=None,
                    help="files of commits removed before matching (full_name, commit_hash)")
    ap.add_argument("--metric-groups", type=Path, default=None, help="metric_group_table.csv of analysis/metric_groups.py")
    a = ap.parse_args()
    cfg = S.load(a.settings)
    for key in ("exclusions.shared_commits", "exclusions.contamination_filter"):
        S.get(cfg, key)
    names = pq.ParquetFile(a.corpus).schema_arrow.names
    runs = runs_from_settings(cfg)
    if a.designs:
        runs = [r for r in runs if r["id"] in set(a.designs)]
    rule = acceptance(cfg)
    by_id = {d.design_id: d for d in enumerate_designs()}
    metrics = metric_columns(names)
    extra = [c for c in ("person_strict", "principal_strict") if c in names]
    columns = ["commit_hash", "arm", *extra, *COVARIATE_COLUMNS, *[c for c in metrics if c not in COVARIATE_COLUMNS]]
    persons = None
    if a.persons:
        per = pd.read_parquet(a.persons, columns=["full_name", "commit_hash", "person_strict", "principal_strict"])
        per["commit_hash"] = per["commit_hash"].astype(str).str.lower()
        persons = dict(tuple(per.groupby("full_name")))
        del per
    excluded = (pd.concat([pd.read_csv(f, usecols=["full_name", "commit_hash"], dtype=str) for f in a.exclusions],
                          ignore_index=True) if a.exclusions else None)
    group_of = dict(pd.read_csv(a.metric_groups)[["metric", "group"]].itertuples(index=False)) if a.metric_groups else {}
    t0 = time.time()
    samples: dict[str, list] = {r["id"]: [] for r in runs}
    for run_id in samples:
        (a.out / run_id).mkdir(parents=True, exist_ok=True)
        pd.DataFrame(columns=RECORD_FIELDS).to_csv(a.out / run_id / "metric_records.csv", index=False)
        pd.DataFrame(columns=["full_name", "ai_commit", "control_commit"]).to_csv(a.out / run_id / "matched_pairs.csv",
                                                                                index=False)
    for n, (repo, g) in enumerate(iter_repos(a.corpus, columns, only=set(a.repos) if a.repos else None), 1):
        g = g.assign(commit_hash=g["commit_hash"].astype(str).str.lower())
        if excluded is not None:
            drop = set(excluded.loc[excluded["full_name"] == repo, "commit_hash"].str.lower())
            g = g[~g["commit_hash"].isin(drop)].reset_index(drop=True)
        codes = person_codes(g, persons, repo) if any(r["same_author"] for r in runs) else None
        hashes = g["commit_hash"].to_numpy()
        for r in runs:
            run_id, spec = r["id"], by_id[r["design"]]
            rec, t, c = run_design_on_repo(g, spec, return_links=True, same_person=codes if r["same_author"] else None)
            samples[run_id].append({"full_name": repo, **{k: rec.get(k) for k in SAMPLE_FIELDS},
                                    "accepted": accepted(rec, rule)})
            if t.size:
                pd.DataFrame({"full_name": repo, "ai_commit": hashes[t], "control_commit": hashes[c]}).to_csv(
                    a.out / run_id / "matched_pairs.csv", mode="a", header=False, index=False)
                rows = [{"full_name": repo, **x} for x in metric_records(g, t, c, outcomes_for(spec.profile, metrics))]
                if rows:
                    pd.DataFrame(rows, columns=RECORD_FIELDS).to_csv(a.out / run_id / "metric_records.csv",
                                                                    mode="a", header=False, index=False)
        print(f"[{n}] {repo} {time.time() - t0:.0f}s", flush=True)

    inf = "inference."
    B, seed, q = S.get(cfg, inf + "bootstrap_iterations"), S.get(cfg, inf + "bootstrap_seed"), S.get(cfg, inf + "fdr_q")
    summary = []
    for r in runs:
        run_id, design, role, spec = r["id"], r["design"], r["role"], by_id[r["design"]]
        smp = pd.DataFrame(samples[run_id])
        smp.to_csv(a.out / run_id / "sample_summary.csv", index=False)
        rec = pd.read_csv(a.out / run_id / "metric_records.csv")
        rec = rec[rec["metric"].isin(set(outcomes_for(spec.profile, metrics)))]
        repos = set(smp.loc[smp["accepted"], "full_name"])
        sub = rec[rec["full_name"].isin(repos)]
        tst = inference.tests(sub, alpha=q)
        tst.to_csv(a.out / run_id / "statistical_tests.csv", index=False)
        inference.bootstrap(sub, B, seed).to_csv(a.out / run_id / "bootstrap_cis.csv", index=False)
        kept = smp[smp["full_name"].isin(repos)]
        summary.append({"run": run_id, "design_id": design, "role": role, "profile": spec.profile,
                        "question": question_for(spec.profile), "n_repos": len(repos),
                        "ai_retained": int(kept["n_ai_matched"].fillna(0).sum()),
                        "n_pairs": int(kept["n_links"].fillna(0).sum()),
                        "n_metrics_tested": int(tst["p_wilcoxon"].notna().sum()),
                        "n_significant_bh": int(tst["significant_bh"].sum()),
                        "n_significant_groups_bh": (len({group_of[m] for m in tst.loc[tst["significant_bh"], "metric"]})
                                                    if group_of else None)})
    pd.DataFrame(summary).to_csv(a.out / "rq1_summary.csv", index=False)
    (a.out / "run_settings.json").write_text(json.dumps({"runs": [r["id"] for r in runs], "acceptance": rule,
                                                         "bootstrap_iterations": B, "seed": seed, "fdr_q": q,
                                                         "exclusions_files": [str(f) for f in a.exclusions or []]},
                                                        indent=2))
    print(pd.DataFrame(summary).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
