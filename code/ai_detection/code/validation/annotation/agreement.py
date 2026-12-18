#!/usr/bin/env python3
"""Measure agreement before the annotators discuss their decisions.

Report raw agreement, Cohen's kappa and nominal Krippendorff's alpha
for the whole sample and each stratum.

Usage:
    python agreement.py --sample sample.csv --a annotator_A.csv --b annotator_B.csv --out agreement.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from validation_metrics import cohen_kappa, confusion_from_pairs, krippendorff_alpha_nominal  # noqa: E402,F401

LABELS = ("TP", "FP", "UNCLEAR")


def agreement(pairs: list[tuple[str, str]]) -> dict:
    if not pairs:
        return {"n": 0}
    return {"n": len(pairs), "raw_agreement": round(sum(a == b for a, b in pairs) / len(pairs), 4),
            "cohen_kappa": round(cohen_kappa(confusion_from_pairs(pairs), LABELS), 4),
            "krippendorff_alpha": round(krippendorff_alpha_nominal(pairs), 4)}


def compare(sample: pd.DataFrame, a: pd.DataFrame, b: pd.DataFrame) -> dict:
    m = sample[["item_id", "stratum", "set"]].merge(a[["item_id", "label"]], on="item_id") \
        .merge(b[["item_id", "label"]], on="item_id", suffixes=("_a", "_b"))
    bad = m[~m["label_a"].isin(LABELS) | ~m["label_b"].isin(LABELS)]
    if len(bad):
        raise SystemExit(f"{len(bad)} items without a valid label (TP, FP, UNCLEAR), e.g. {bad.item_id.iloc[0]}")
    if len(m) != len(sample):
        raise SystemExit(f"{len(sample) - len(m)} sampled items are missing from a sheet")
    pairs = list(zip(m["label_a"], m["label_b"]))
    out = {"overall": agreement(pairs), "per_stratum": {}}
    for name, g in m.groupby("stratum"):
        out["per_stratum"][name] = agreement(list(zip(g["label_a"], g["label_b"])))
    out["disagreements"] = m.loc[m["label_a"] != m["label_b"], "item_id"].tolist()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", type=Path, required=True)
    ap.add_argument("--a", type=Path, required=True)
    ap.add_argument("--b", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    res = compare(*(pd.read_csv(p, dtype=str, keep_default_na=False) for p in (args.sample, args.a, args.b)))
    args.out.write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res["overall"]), f"disagreements: {len(res['disagreements'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
