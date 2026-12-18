"""Recreate the published threshold ladder from the released repository inventory."""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from selection.select_repositories import threshold_ladder


def figure_ladder(repositories: pd.DataFrame) -> pd.DataFrame:
    keep = repositories["collection"].eq("detected") & ~repositories["selection"].isin(
        ["near_duplicate", "over_50000_commits"])
    eligible = repositories.loc[keep, ["full_name", "hca_commits"]]
    if eligible.empty or eligible.full_name.duplicated().any() or eligible.hca_commits.isna().any():
        raise ValueError("Expected distinct eligible repositories with HCA counts")
    candidates = eligible.rename(columns={"hca_commits": "t"}).assign(status="success")
    return threshold_ladder(candidates).rename(columns={
        "threshold": "t", "repos": "repositories", "ai_commits": "hca_commits",
        "share_repos": "share_repositories", "share_ai_commits": "share_hca_commits",
    })


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="replication package root containing repositories/repositories.csv")
    parser.add_argument("--out", type=Path, required=True, help="new CSV outside the replication package")
    args = parser.parse_args()
    if args.out.resolve().is_relative_to(args.data.resolve()):
        parser.error("Choose an output path outside the replication package.")
    table = figure_ladder(pd.read_csv(args.data / "repositories/repositories.csv"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out, index=False, lineterminator="\n")


if __name__ == "__main__":
    main()
