#!/usr/bin/env python3
"""Build the per-commit fix links and exclusions used for RQ3.

For each evidence definition, record days to the earliest linked fix.
The structural field identifies changes above the R-SZZ limits and changes
with no added Java lines. Write these exclusions to a separate CSV for matching.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from analysis.corpus.build import dataset_path

DAY = 86400.0
DATASET_COLUMNS = ["commit_hash", "date", "buggy", "LA", "large_change_metric_skip"]
COLUMNS = ["full_name", "commit_hash", "structural", "days_to_fix", "days_to_fix_a1", "days_to_fix_a1_b"]
# Fix sets: column suffix -> rungs (a fix enters when it is not excluded and has one of the rungs).
FIX_SETS = {"": None, "_a1": ("a1",), "_a1_b": ("a1", "b")}


def repo_dir(results: Path, full_name: str) -> Path:
    owner, repo = full_name.split("/", 1)
    return results / f"{owner}_{repo}"


def szz_output(directory: Path) -> Path | None:
    """bic_rszz_merged.json, or the only other SZZ output; None when there is none."""
    out = directory / "SZZ" / "out"
    merged = out / "bic_rszz_merged.json"
    if merged.exists():
        return merged
    found = sorted(p for p in out.glob("bic_rszz_*.json") if not p.name.endswith(".validation.json"))
    if len(found) > 1:
        raise ValueError(f"{directory.name}: {len(found)} SZZ outputs and no bic_rszz_merged.json")
    return found[0] if found else None


def fix_sets(ladder: pd.DataFrame) -> dict[str, set[str]]:
    """The fixes of each set, from the ladder."""
    excluded = ladder["excluded"].astype(object)
    keep = excluded.isna() | (excluded.astype(str).str.strip() == "")
    flag = {c: ladder[c].fillna(False).astype(bool) for c in ("a1", "b", "primary")}
    hashes = ladder["commit_hash"].astype(str).str.lower()
    out = {}
    for suffix, rungs in FIX_SETS.items():
        sel = flag["primary"] if rungs is None else keep & np.logical_or.reduce([flag[r] for r in rungs])
        out[suffix] = set(hashes[sel])
    return out


def first_fix_time(entries: list[dict], fixes: set[str]) -> dict[str, float]:
    """{inducer: committer time of its earliest fix in `fixes`}."""
    first: dict[str, float] = {}
    for e in entries:
        if str(e.get("fix_commit_hash", "")).lower() not in fixes:
            continue
        inducers = e.get("inducing_commit_hash") or []
        if isinstance(inducers, str):
            inducers = [inducers]
        if inducers and e.get("fix_commit_time") is None:
            raise ValueError(f"fix {e.get('fix_commit_hash')}: no fix_commit_time in the SZZ output")
        for h in inducers:
            h = str(h).lower()
            t = float(e["fix_commit_time"])
            if h not in first or t < first[h]:
                first[h] = t
    return first


def structural(la: pd.Series, over_cap: pd.Series) -> pd.Series:
    la = pd.to_numeric(la, errors="coerce")
    over = over_cap.map(lambda v: str(v).strip().lower() in ("true", "1", "1.0"))
    return pd.Series(np.where(over, "over_cap", np.where(la == 0, "zero_added_lines", "")), index=la.index)


def repo_outcomes(directory: Path, full_name: str, dataset: pd.DataFrame) -> pd.DataFrame:
    """The outcome rows of one repository."""
    d = dataset.assign(commit_hash=dataset["commit_hash"].astype(str).str.lower())
    t = pd.to_numeric(d["date"], errors="coerce").to_numpy(float)
    out = pd.DataFrame({"full_name": full_name, "commit_hash": d["commit_hash"],
                        "structural": structural(d["LA"], d["large_change_metric_skip"]).to_numpy()})
    buggy = pd.to_numeric(d["buggy"].map(lambda v: {"true": 1, "false": 0}.get(str(v).strip().lower(), v)),
                          errors="coerce").fillna(0).astype(bool).to_numpy()
    szz = szz_output(directory)
    if szz is None:
        if buggy.any():
            raise ValueError(f"{full_name}: buggy commits but no SZZ output")
        entries, sets = [], {s: set() for s in FIX_SETS}
    else:
        entries = json.loads(szz.read_text())
        sets = fix_sets(pd.read_parquet(directory / "fix_evidence.parquet"))
    for suffix, fixes in sets.items():
        first = first_fix_time(entries, fixes)
        fix_t = np.array([first.get(h, np.nan) for h in out["commit_hash"]], float)
        out[f"days_to_fix{suffix}"] = (fix_t - t) / DAY
    differ = int((out["days_to_fix"].notna().to_numpy() != buggy).sum())
    if differ:
        raise ValueError(f"{full_name}: {differ} commits where buggy differs from the SZZ output of the primary fixes")
    return out[COLUMNS]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--repos", type=Path, required=True, help="processing.csv of the repository selection")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    parts = []
    for name in pd.read_csv(a.repos)["full_name"]:
        ds = pd.read_csv(dataset_path(a.results, name), usecols=DATASET_COLUMNS, dtype={"commit_hash": str},
                         low_memory=False)
        parts.append(repo_outcomes(repo_dir(a.results, name), name, ds))
    out = pd.concat(parts, ignore_index=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(a.out, index=False)
    s = out[out["structural"] != ""]
    s[["full_name", "commit_hash", "structural"]].rename(columns={"structural": "reason"}).to_csv(
        a.out.with_name(a.out.stem + "_structural.csv"), index=False)
    print(f"{len(out)} commits; structural: {s['structural'].value_counts().to_dict()}; "
          f"buggy {int(out['days_to_fix'].notna().sum())}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
