#!/usr/bin/env python3
"""Audit of the deterministic AI attributions (HCA and the PR channel).

Four strata:
  verified_trailer   the detector's approved evidence is a trailer (co-author, declared trailer, session);
  agent_author       an approved evidence on the author identity;
  agent_committer    an approved evidence on the committer identity, none on the author;
  pr_channel         attributed by the PR channel only (not HCA for the detector).
The same number of commits per stratum (`hca_audit_per_stratum` in configs/annotation.yaml) is drawn with
the fixed seed from the processed repositories, into one blind sheet. After labelling, `estimate` gives the
error rate per stratum with a Wilson CI and the exact Clopper-Pearson bounds (with no error found, the one-sided
95% upper bound is the result: 1 - 0.05 ** (1 / n), 2.95% for n = 100).

Usage:
    python hca_audit.py sample   --details-dir DET/details --pr-channel pr_channel.parquet \
        --repos processing.csv --config configs/annotation.yaml --out-dir OUT
    python hca_audit.py estimate --sample OUT/hca_sample.csv --labels labelled.csv --out audit.json
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from annotation_sample import sheet  # noqa: E402
from validation_metrics import wilson_ci  # noqa: E402

STRATA = ("verified_trailer", "agent_author", "agent_committer", "pr_channel")


def stratum(evidence_json: str) -> str:
    scopes = {e.get("scope") for e in json.loads(evidence_json or "[]") if e.get("strength") == "approved"}
    if "author" in scopes:
        return "agent_author"
    if "committer" in scopes:
        return "agent_committer"
    return "verified_trailer"


def population(details_dir: Path, pr_channel: Path, repos: set[str]) -> pd.DataFrame:
    parts = []
    for f in sorted(details_dir.glob("*.csv")):
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        if not d.empty:
            parts.append(d[d["full_name"].isin(repos)])
    det = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["full_name", "commit_hash"])
    hca = det[pd.to_numeric(det["ai_state"], errors="coerce") == 1].copy()
    hca["stratum"] = hca["ai_evidence_json"].map(stratum)
    ch = pd.read_parquet(pr_channel)
    ch = ch[ch["pr_channel_ai"].astype(bool) & ch["full_name"].isin(repos)]
    only = ch.merge(hca[["full_name", "commit_hash"]], on=["full_name", "commit_hash"], how="left", indicator=True)
    only = only[only["_merge"] == "left_only"][["full_name", "commit_hash"]]
    only = only.merge(det, on=["full_name", "commit_hash"], how="left")       # message and identities when known
    only["stratum"] = "pr_channel"
    return pd.concat([hca, only], ignore_index=True).sort_values(["stratum", "full_name", "commit_hash"])


def draw(pop: pd.DataFrame, per_stratum: int, seed: int) -> pd.DataFrame:
    rng = random.Random(seed)
    picked = []
    for name in STRATA:
        idx = list(pop.index[pop["stratum"] == name])
        picked += rng.sample(idx, min(per_stratum, len(idx)))
    s = pop.loc[picked].copy()
    order = list(range(1, len(s) + 1))
    rng.shuffle(order)
    s.insert(0, "item_id", [f"H{n:04d}" for n in order])
    return s.sort_values("item_id").reset_index(drop=True)


def clopper_pearson(errors: int, n: int) -> dict:
    """Exact (Clopper-Pearson) bounds of an error rate: the one-sided 95% upper bound (with no error,
    1 - 0.05 ** (1 / n)) and the two-sided 95% interval."""
    from scipy.stats import beta
    if n == 0:
        return {"upper_95_one_sided": float("nan"), "low_95": float("nan"), "high_95": float("nan")}
    return {"upper_95_one_sided": 1.0 if errors >= n else float(beta.ppf(0.95, errors + 1, n - errors)),
            "low_95": 0.0 if errors == 0 else float(beta.ppf(0.025, errors, n - errors + 1)),
            "high_95": 1.0 if errors >= n else float(beta.ppf(0.975, errors + 1, n - errors))}


def estimate(sample: pd.DataFrame, labels: pd.DataFrame) -> dict:
    m = sample[["item_id", "stratum"]].merge(labels[["item_id", "label"]], on="item_id")
    out = {}
    for name, g in m.groupby("stratum"):
        judged = g[g["label"].isin(["TP", "FP"])]
        errors = int((judged["label"] == "FP").sum())
        out[name] = {"n": int(len(g)), "judged": int(len(judged)), "unclear": int((g["label"] == "UNCLEAR").sum()),
                     "errors": errors, "error_rate_wilson": wilson_ci(errors, int(len(judged))),
                     "error_rate_clopper_pearson": clopper_pearson(errors, int(len(judged)))}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["sample", "estimate"])
    ap.add_argument("--details-dir", type=Path)
    ap.add_argument("--pr-channel", type=Path)
    ap.add_argument("--repos", type=Path, help="processing.csv of selection/select_repositories.py select")
    ap.add_argument("--config", type=Path)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--sample", type=Path)
    ap.add_argument("--labels", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if a.step == "sample":
        cfg = yaml.safe_load(a.config.read_text()) or {}
        if cfg.get("hca_audit_per_stratum") is None:
            raise SystemExit(f"{a.config}: hca_audit_per_stratum not set yet")
        repos = set(pd.read_csv(a.repos)["full_name"])
        s = draw(population(a.details_dir, a.pr_channel, repos), int(cfg["hca_audit_per_stratum"]), int(cfg["seed"]))
        a.out_dir.mkdir(parents=True, exist_ok=True)
        s.to_csv(a.out_dir / "hca_sample.csv", index=False)
        sheet(s).to_csv(a.out_dir / "hca_sheet.csv", index=False)
        print(s["stratum"].value_counts().to_dict())
    else:
        res = estimate(pd.read_csv(a.sample, dtype=str), pd.read_csv(a.labels, dtype=str, keep_default_na=False))
        a.out.write_text(json.dumps(res, indent=2) + "\n")
        print(json.dumps(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
