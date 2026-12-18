#!/usr/bin/env python3
"""The person's review of the items the jury routes to a human, and the final label of every item.

  build  from `to_review.csv` (jury_stats.py apply, then the summary script: items without a decision, blind)
         the review inputs, one CSV per kind of item (commit, pr_text, inner), each row with an item_id,
         ordered by repository; and `review_map.csv` (item_id -> full_name, item key, kind). The person labels
         the three CSVs. The commit link of a PR text is its squash commit; that of an inner commit is the
         inner commit.
  merge  the final label of every item: the jury's label where it decides; the person's label (the labelled
         review CSV) where the jury routes to a human; and, for the commits of the annotated sample, the
         gold label (the human label governs). Every routed item must have a label.

Usage:
    python review.py build --to-review to_review.csv --out-dir REVIEW
    python review.py merge --verdicts verdicts.csv --map REVIEW/review_map.csv --labels labels.csv \
        [--gold gold.csv --sample sample.csv] --out verdicts_final.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

KEY = ["full_name", "commit_hash"]
KINDS = ("commit", "pr_text", "inner")
LABELS = {"TP", "FP", "UNCLEAR"}


def link_hash(key: str, kind: str, squash: str) -> str:
    """The commit a reviewer opens on GitHub: the commit, the squash commit of a PR text, the inner commit."""
    if kind == "pr_text":
        return squash or key.split(":", 1)[0]
    if kind == "inner":
        return key.split(":", 1)[1]
    return key


def build(to_review: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    df = to_review.copy()
    df["kind"] = df["kind"].where(df["kind"].isin(KINDS), "commit")
    df["_order"] = df["kind"].map({k: i for i, k in enumerate(KINDS)})
    df = df.sort_values(["_order", "full_name", "commit_date", "commit_hash"]).reset_index(drop=True)
    df["item_id"] = [f"J{i + 1:04d}" for i in range(len(df))]
    mapping = df[["item_id", "full_name", "commit_hash", "kind"]].rename(columns={"commit_hash": "item_key"})
    view = df.assign(commit_hash=[link_hash(k, kind, s) for k, kind, s in
                                  zip(df["commit_hash"], df["kind"], df.get("squash_commit", ""))])
    cols = ["item_id", "full_name", "commit_hash", "commit_date", "author_name", "author_email", "committer_name",
            "committer_email", "commit_message", "ai_evidence_json", "ai_spans_json"]
    parts = {k: view.loc[view["kind"] == k, [c for c in cols if c in view.columns]] for k in KINDS}
    return parts, mapping


def merge(verdicts: pd.DataFrame, mapping: pd.DataFrame, labels: pd.DataFrame,
          gold: pd.DataFrame | None = None, sample: pd.DataFrame | None = None) -> pd.DataFrame:
    v = verdicts.copy()
    v["final_label"] = v["final_label"].fillna("").astype(str)
    v["label_source"] = ["jury" if r == "jury" else "" for r in v["route"]]
    lab = labels[["item_id", "label"]].merge(mapping, on="item_id", how="inner")
    bad = sorted(set(lab["label"]) - LABELS)
    if bad:
        raise SystemExit(f"labels other than TP, FP, UNCLEAR: {bad}")
    if lab["item_id"].duplicated().any():
        raise SystemExit("an item has two labels")
    person = dict(zip(zip(lab["full_name"], lab["item_key"]), lab["label"]))
    keys = list(zip(v["full_name"], v["commit_hash"]))
    for i, k in enumerate(keys):
        if v.at[i, "route"] != "jury" and k in person:
            v.at[i, "final_label"], v.at[i, "label_source"] = person[k], "person"
    if gold is not None and sample is not None:
        g = gold.merge(sample[["item_id", *KEY]], on="item_id")
        gl = dict(zip(zip(g["full_name"], g["commit_hash"].str.lower()), g["gold_label"]))
        for i, (n, h) in enumerate(keys):
            if (n, str(h).lower()) in gl:
                v.at[i, "final_label"], v.at[i, "label_source"] = gl[(n, str(h).lower())], "gold"
    missing = v[(v["final_label"] == "")]
    if len(missing):
        raise SystemExit(f"{len(missing)} items without a final label, e.g. {missing[KEY].iloc[0].tolist()}")
    return v


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    b = sub.add_parser("build")
    b.add_argument("--to-review", type=Path, required=True)
    b.add_argument("--out-dir", type=Path, required=True)
    m = sub.add_parser("merge")
    m.add_argument("--verdicts", type=Path, required=True)
    m.add_argument("--map", type=Path, required=True)
    m.add_argument("--labels", type=Path, nargs="+", required=True)
    m.add_argument("--gold", type=Path)
    m.add_argument("--sample", type=Path)
    m.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    read = lambda p: pd.read_csv(p, dtype=str, keep_default_na=False)  # noqa: E731
    if a.step == "build":
        parts, mapping = build(read(a.to_review))
        a.out_dir.mkdir(parents=True, exist_ok=True)
        for k, part in parts.items():
            part.to_csv(a.out_dir / f"review_{k}.csv", index=False)
        mapping.to_csv(a.out_dir / "review_map.csv", index=False)
        print({k: len(p) for k, p in parts.items()}, "->", a.out_dir)
        return 0
    labels = pd.concat([read(p) for p in a.labels], ignore_index=True)
    v = merge(read(a.verdicts), read(a.map), labels, read(a.gold) if a.gold else None,
              read(a.sample) if a.sample else None)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    v.to_csv(a.out, index=False)
    print(pd.crosstab(v["label_source"], v["final_label"], margins=True).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
