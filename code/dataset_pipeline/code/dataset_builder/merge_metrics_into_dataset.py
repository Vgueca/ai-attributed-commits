#!/usr/bin/env python3
"""
Merge metrics computed early on all_commits.csv into the final labeled dataset.

This keeps the expensive metrics stage independent from SZZ/dataset labeling:
1. metrics run as soon as all_commits.csv exists
2. create_dataset.py / AI labeling finish later
3. this script performs the final join by commit_hash
"""

import argparse
from pathlib import Path

import pandas as pd


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge metrics CSV into labeled dataset by commit_hash")
    parser.add_argument("--dataset", required=True, help="Path to complete_dataset.csv (or AI-labeled dataset)")
    parser.add_argument("--metrics", required=True, help="Path to metrics CSV computed from all_commits.csv")
    parser.add_argument("--output", required=True, help="Path to output merged CSV")
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    metrics_path = Path(args.metrics)
    output_path = Path(args.output)

    if not dataset_path.is_file():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")
    if not metrics_path.is_file():
        raise FileNotFoundError(f"Metrics file not found: {metrics_path}")

    dataset_df = pd.read_csv(dataset_path)
    metrics_df = pd.read_csv(metrics_path)

    if "commit_hash" not in dataset_df.columns:
        raise ValueError("Dataset is missing required column: commit_hash")
    if "commit_hash" not in metrics_df.columns:
        raise ValueError("Metrics CSV is missing required column: commit_hash")

    dataset_df["__merge_row_id"] = range(len(dataset_df))

    if metrics_df["commit_hash"].duplicated().any():
        metrics_df = metrics_df.drop_duplicates(subset=["commit_hash"], keep="last")

    metric_cols = [col for col in metrics_df.columns if col != "commit_hash" and col not in dataset_df.columns]
    metrics_view = metrics_df[["commit_hash"] + metric_cols]

    merged = dataset_df.merge(metrics_view, on="commit_hash", how="left", sort=False)
    merged = merged.sort_values("__merge_row_id").drop(columns=["__merge_row_id"])

    missing_metrics = int(merged[metric_cols].isna().all(axis=1).sum()) if metric_cols else 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(output_path, index=False)

    print(f"[merge_metrics_into_dataset] dataset rows:  {len(dataset_df)}")
    print(f"[merge_metrics_into_dataset] metrics rows:  {len(metrics_df)}")
    print(f"[merge_metrics_into_dataset] merged rows:   {len(merged)}")
    print(f"[merge_metrics_into_dataset] new columns:   {len(metric_cols)}")
    print(f"[merge_metrics_into_dataset] rows w/o match: {missing_metrics}")
    print(f"[merge_metrics_into_dataset] saved: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
