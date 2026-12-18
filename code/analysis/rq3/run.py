#!/usr/bin/env python3
"""Compare bug-inducing label rates on the pairs rematched for RQ3.

Use --rq1-rematched for the three RQ3 samples. Keep each sample fixed
across the three definitions of a fix. Write the pooled estimates to
rq3_summary.csv and the repository counts to rq3_repos.csv.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from analysis import settings as S
from analysis.rq3.stats import pooled_rd_rr

DEFINITIONS = [("buggy", "days_to_fix", "all accepted sources"),
               ("buggy_a1_b", "days_to_fix_a1_b", "bug report or PR"),
               ("buggy_a1", "days_to_fix_a1", "bug report only")]


def designs(cfg: dict) -> list[tuple[str, str]]:
    """(label, RQ1 run id) of the three RQ3 designs."""
    p0, p1 = S.get(cfg, "matching.primary_designs.P0"), S.get(cfg, "matching.primary_designs.P1")
    return [("TMD", p0), ("TSMD", p1), ("TSMD_same_author", f"{p1}__same_author")]


def accepted_pairs(rq1: Path, run: str) -> pd.DataFrame:
    smp = pd.read_csv(rq1 / run / "sample_summary.csv")
    repos = set(smp.loc[smp["accepted"].astype(bool), "full_name"])
    pairs = pd.read_csv(rq1 / run / "matched_pairs.csv", dtype=str)
    return pairs[pairs["full_name"].isin(repos)].reset_index(drop=True)


def with_outcomes(pairs: pd.DataFrame, outcomes: pd.DataFrame) -> pd.DataFrame:
    """The pairs with the outcome columns of both commits (suffixes _ai and _c)."""
    o = outcomes.set_index(["full_name", "commit_hash"])
    out = pairs.copy()
    for side, col in (("_ai", "ai_commit"), ("_c", "control_commit")):
        key = pd.MultiIndex.from_arrays([pairs["full_name"], pairs[col].str.lower()])
        missing = ~key.isin(o.index)
        if missing.any():
            raise SystemExit(f"{int(missing.sum())} matched commits without outcomes, e.g. {key[missing][0]}")
        part = o.reindex(key).reset_index(drop=True).add_suffix(side)
        out = pd.concat([out, part], axis=1)
    return out


def per_repo(p: pd.DataFrame, days: str) -> pd.DataFrame:
    """Pairs and events per repository (full_name ascending) for one label definition."""
    a, c = ~p[f"{days}_ai"].isna().to_numpy(), ~p[f"{days}_c"].isna().to_numpy()
    d = pd.DataFrame({"full_name": p["full_name"].to_numpy(), "a": a.astype(int), "c": c.astype(int)})
    return (d.groupby("full_name").agg(pairs=("a", "size"), ai_events=("a", "sum"), control_events=("c", "sum"))
            .reset_index().sort_values("full_name").reset_index(drop=True))


def check(p: pd.DataFrame, run: str) -> None:
    """Stop when a pair holds a structural commit, an AI commit is matched twice, or the definitions do not nest."""
    structural = (p["structural_ai"] != "") | (p["structural_c"] != "")
    if structural.any():
        raise SystemExit(f"{run}: {int(structural.sum())} pairs with a structural commit; run analysis/rq1/run.py "
                         "with --exclusions <outcomes>_structural.csv")
    if p.duplicated(["full_name", "ai_commit"]).any():
        raise SystemExit(f"{run}: an AI commit is matched more than once")
    for side in ("_ai", "_c"):
        a1, a1b, allv = (~p[f"days_to_fix_a1{side}"].isna(), ~p[f"days_to_fix_a1_b{side}"].isna(),
                         ~p[f"days_to_fix{side}"].isna())
        if (a1 & ~a1b).any() or (a1b & ~allv).any():
            raise SystemExit(f"{run}: the label definitions do not nest")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rq1-rematched", type=Path, required=True, help="RQ1 output matched without the structural commits")
    ap.add_argument("--outcomes", type=Path, required=True, help="rq3_outcomes.parquet of analysis/rq3/outcomes.py")
    ap.add_argument("--corpus", type=Path, required=True, help="corpus.parquet (Churn of the paired commits)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--settings", type=Path, default=None)
    a = ap.parse_args()
    cfg = S.load(a.settings)
    b, seed = S.get(cfg, "inference.bootstrap_iterations"), S.get(cfg, "inference.bootstrap_seed")
    outcomes = pd.read_parquet(a.outcomes)
    outcomes["commit_hash"] = outcomes["commit_hash"].astype(str).str.lower()
    if outcomes.duplicated(["full_name", "commit_hash"]).any():
        raise SystemExit("duplicate (full_name, commit_hash) keys in the outcomes")
    churn = pq.read_table(a.corpus, columns=["project", "commit_hash", "Churn"]).to_pandas()
    churn = churn.assign(commit_hash=churn["commit_hash"].astype(str).str.lower()).set_index(["project", "commit_hash"])["Churn"]
    rows, repo_rows = [], []
    for label, run in designs(cfg):
        pairs = accepted_pairs(a.rq1_rematched, run)
        p = with_outcomes(pairs, outcomes)
        check(p, run)
        groups = {name: per_repo(p, days) for name, days, _ in DEFINITIONS}
        first = groups[DEFINITIONS[0][0]]
        est = pooled_rd_rr({k: (g["ai_events"].to_numpy(), g["control_events"].to_numpy()) for k, g in groups.items()},
                           first["pairs"].to_numpy(), b, seed)
        size_ai = churn.reindex(pd.MultiIndex.from_arrays([p["full_name"], p["ai_commit"].str.lower()])).to_numpy(float)
        size_c = churn.reindex(pd.MultiIndex.from_arrays([p["full_name"], p["control_commit"].str.lower()])).to_numpy(float)
        distinct = p.drop_duplicates(["full_name", "control_commit"])
        for name, days, evidence in DEFINITIONS:
            e = est[name]
            rows.append({"design": label, "run": run, "outcome": name, "evidence": evidence,
                         "repos": e["repos"], "pairs": e["pairs"], "ai_commits": int(p["ai_commit"].nunique()),
                         "distinct_controls": len(distinct), "ai_positive": e["ai_positive"],
                         "control_positive_occurrences": e["control_positive_occurrences"],
                         "distinct_positive_controls": int((~distinct[f"{days}_c"].isna()).sum()),
                         "ai_rate": e["ai_rate"], "control_rate": e["control_rate"], "rd_pp": e["rd_pp"],
                         "rd_pp_ci95_lo": e["rd_pp_ci95"][0], "rd_pp_ci95_hi": e["rd_pp_ci95"][1],
                         "rr": e["rr"], "rr_ci95_lo": e["rr_ci95"][0], "rr_ci95_hi": e["rr_ci95"][1],
                         "rr_zero_denominator_replicates": e["rr_zero_denominator_replicates"],
                         "ai_median_churn": float(np.median(size_ai)), "control_median_churn": float(np.median(size_c))})
            repo_rows.append(groups[name].assign(design=label, run=run, outcome=name))
        print(f"{label} {run}: {len(p)} pairs in {p['full_name'].nunique()} repositories", flush=True)
    a.out.mkdir(parents=True, exist_ok=True)
    out = pd.DataFrame(rows)
    out.to_csv(a.out / "rq3_summary.csv", index=False)
    pd.concat(repo_rows, ignore_index=True).to_csv(a.out / "rq3_repos.csv", index=False)
    (a.out / "run_settings.json").write_text(json.dumps({
        "designs": dict(designs(cfg)), "bootstrap_iterations": b, "seed": seed,
        "rq1_rematched": str(a.rq1_rematched), "outcomes": str(a.outcomes)}, indent=2))
    print(out[["design", "outcome", "repos", "pairs", "ai_rate", "control_rate", "rd_pp", "rd_pp_ci95_lo",
               "rd_pp_ci95_hi", "rr"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
