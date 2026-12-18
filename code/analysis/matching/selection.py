#!/usr/bin/env python3
"""Select a matching design for each profile without using outcomes.

The scale command compares raw and log-transformed Churn. The shortlist
command applies repository and commit retention thresholds, then checks
neighbouring designs before ranking the candidates.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import skew

from analysis import settings as S
from analysis.matching.corpus import iter_repos
from analysis.matching.designs import CALIPERS, WINDOWS

DISTANCE_ORDER = {"Dsum": 0, "Dmah": 1, "Drank": 2, "-": 0}
DESIGN = re.compile(r"^(P\d)_W(\d+)(?:_(D\w+?)_C([0-9p]+))?(?:_S(\w+?))?_(OPT)(\d+)$")


def churn_scale_rule(cache: Path) -> dict:
    """Median within-repository skewness of raw and log1p Churn, and the scale the rule picks."""
    raw, log = [], []
    for _, g in iter_repos(cache, ["Churn"]):
        x = g["Churn"].to_numpy(float)
        x = x[np.isfinite(x)]
        if x.size >= 3 and np.ptp(x) > 0:
            raw.append(float(skew(x)))
            log.append(float(skew(np.log1p(np.clip(x, 0, None)))))
    med_raw, med_log = float(np.median(raw)), float(np.median(log))
    scale = "log1p" if med_raw > 2 and abs(med_log) < med_raw else "raw"
    return {"repositories": len(raw), "median_skew_raw": med_raw, "median_skew_log1p": med_log, "churn_scale": scale}


def parse(design_id: str) -> dict:
    m = DESIGN.match(design_id)
    if not m:
        raise ValueError(f"not a design id: {design_id}")
    profile, window, distance, caliper, scale, method, param = m.groups()
    return {"design_id": design_id, "profile": profile, "window": int(window), "distance": distance or "-",
            "caliper": float(caliper.replace("p", ".")) if caliper else None,
            "scale": {"log": "log1p", "raw": "raw"}.get(scale or "", None), "method": method,
            "param": int(param) if param else None}


def design_table(diag: pd.DataFrame, max_asmd: float, min_ess: float, min_matched: int) -> pd.DataFrame:
    """Per design: accepted repositories, AI commits kept in them, median max ASMD among them."""
    ok = diag[diag["status"] == "ok"]
    acc = ok[(ok["max_asmd_own"] <= max_asmd) & (ok["ess_controls"] >= min_ess) & (ok["n_ai_matched"] >= min_matched)]
    t = acc.groupby("design_id").agg(repos=("full_name", "nunique"), ai_kept=("n_ai_matched", "sum"),
                                     median_max_asmd=("max_asmd_own", "median"))
    meta = pd.DataFrame([parse(d) for d in diag["design_id"].unique()])
    return meta.merge(t, left_on="design_id", right_index=True, how="left").fillna({"repos": 0, "ai_kept": 0})


def _neighbours(r, g: pd.DataFrame) -> set[str]:
    same = g[g["distance"] == r.distance]
    out = set()
    for o in same.itertuples():
        dw = abs(WINDOWS.index(o.window) - WINDOWS.index(r.window))
        dc = 0 if pd.isna(r.caliper) else abs(CALIPERS.index(o.caliper) - CALIPERS.index(r.caliper))
        if dw + dc == 1:
            out.add(o.design_id)
    return out


def shortlist(table: pd.DataFrame, profile: str, *, method: str, reuse_cap: int, churn_scale: str,
              margin: float, min_repos_share: float, plateau: bool = True) -> pd.DataFrame:
    tag = {"optimal_capped": "OPT"}[method]
    g = table[(table["profile"] == profile) & (table["method"] == tag) & (table["param"] == reuse_cap)]
    g = g[g["scale"].isna() | (g["scale"] == churn_scale)]
    if g.empty or g["repos"].max() == 0:
        return g.iloc[0:0]
    candidates = g
    g = g[g["repos"] >= min_repos_share * g["repos"].max()]
    best = g["ai_kept"].max()
    s = g[g["ai_kept"] >= margin * best].copy()
    s["plateau_waived"] = False
    if plateau:
        ok = set(s["design_id"])
        s["neighbours_in_shortlist"] = [len(_neighbours(r, candidates) & ok) for r in s.itertuples()]
        s["neighbours"] = [len(_neighbours(r, candidates)) for r in s.itertuples()]
        on = s[(s["neighbours_in_shortlist"] >= 1) | (s["neighbours"] == 0)].copy()
        # Waive the neighbour check if it would empty the shortlist.
        s = on if len(on) else s.assign(plateau_waived=True)
    s["share_of_best"] = s["ai_kept"] / best
    s["_rank_distance"] = (s["distance"] == "Drank").astype(int)
    s["_caliper"] = pd.to_numeric(s["caliper"], errors="coerce").fillna(0.0)
    s["_distance"] = s["distance"].map(DISTANCE_ORDER)
    s = s.sort_values(["_rank_distance", "_caliper", "window", "_distance", "design_id"])
    s.insert(0, "order", range(1, len(s) + 1))
    return s.drop(columns=["_rank_distance", "_caliper", "_distance"]).reset_index(drop=True)


def read_diagnostics(path: Path) -> pd.DataFrame:
    files = [path] if path.is_file() else sorted(path.glob("**/repo_diagnostics.csv"))
    cols = ["design_id", "full_name", "status", "n_ai_matched", "ess_controls", "max_asmd_own"]
    return pd.concat([pd.read_csv(f, usecols=cols) for f in files], ignore_index=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    a = sub.add_parser("scale")
    a.add_argument("--cache", type=Path, required=True)
    b = sub.add_parser("shortlist")
    b.add_argument("--diagnostics", type=Path, required=True)
    b.add_argument("--settings", type=Path, default=None)
    b.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.step == "scale":
        print(json.dumps(churn_scale_rule(args.cache), indent=2))
        return 0
    cfg = S.load(args.settings)
    m = "matching."
    table = design_table(read_diagnostics(args.diagnostics), S.get(cfg, m + "acceptance.max_asmd"),
                         S.get(cfg, m + "acceptance.min_control_ess"),
                         S.get(cfg, m + "acceptance.min_matched_ai_commits"))
    args.out.mkdir(parents=True, exist_ok=True)
    picks = {}
    for profile in ("P0", "P1"):
        s = shortlist(table, profile, method=S.get(cfg, m + "method"), reuse_cap=S.get(cfg, m + "reuse_cap"),
                      churn_scale=S.get(cfg, m + "churn_scale"),
                      margin=S.get(cfg, m + "design_selection.margin_ai_kept"),
                      min_repos_share=S.get(cfg, m + "design_selection.min_repos_share_of_best"),
                      plateau=S.get(cfg, m + "design_selection.plateau"))
        s.to_csv(args.out / f"shortlist_{profile}.csv", index=False)
        picks[profile] = s["design_id"].iloc[0] if len(s) else None
        print(f"{profile}: {len(s)} designs in the shortlist; default {picks[profile]}")
    (args.out / "default_designs.json").write_text(json.dumps(picks, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
