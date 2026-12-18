#!/usr/bin/env python3
"""List commits to leave out before building the corpus or matching pairs.

Use no-github-row and no-identity before the corpus join. For matching,
contamination excludes both groups from the first BAN or OFF date.
Each output row gives full_name, commit_hash and reason.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from analysis.matching.corpus import iter_repos

CLASSES = ("BAN", "OFF")


def event_days(regimes: pd.DataFrame, classes=CLASSES) -> dict[str, int]:
    """{repository: day index (days since 1970-01-01, UTC) of its earliest BAN or OFF event}."""
    r = regimes[regimes["class"].isin(classes) & regimes["since"].notna() & (regimes["since"].astype(str) != "")]
    days = pd.to_datetime(r["since"].astype(str).str[:10], utc=True)
    r = r.assign(day=((days - pd.Timestamp("1970-01-01", tz="UTC")).dt.days).astype(int))
    return r.groupby("full_name")["day"].min().to_dict()


def contamination(corpus: Path, regimes: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    first = event_days(regimes)
    removed, report = [], []
    for repo, g in iter_repos(corpus, ["commit_hash", "arm", "match_day_index"], drop_all_nan=False, only=set(first)):
        after = g["match_day_index"].to_numpy(float) >= first[repo]
        arm = g["arm"].astype(str)
        removed.append(pd.DataFrame({"full_name": repo, "commit_hash": g.loc[after, "commit_hash"],
                                     "reason": "after_ban_or_off"}))
        row = {"full_name": repo, "since": str(pd.Timestamp(first[repo], unit="D").date())}
        for a in ("ai", "control", "excluded"):
            n, k = int((arm == a).sum()), int(((arm == a).to_numpy() & after).sum())
            row.update({f"{a}_commits": n, f"{a}_removed": k})
        row["ai_left"] = row["ai_commits"] - row["ai_removed"]
        report.append(row)
    cols = ["full_name", "commit_hash", "reason"]
    out = pd.concat(removed, ignore_index=True) if removed else pd.DataFrame(columns=cols)
    return out[cols], pd.DataFrame(report)


def no_github_row(corpus: Path | None, github_dir: Path, commits: pd.DataFrame | None = None) -> pd.DataFrame:
    """From the corpus, or from a commit list (full_name, commit_hash) before the corpus is built."""
    groups = (iter_repos(corpus, ["commit_hash"], drop_all_nan=False) if commits is None
              else commits.groupby("full_name", sort=False))
    rows = []
    for repo, g in groups:
        f = github_dir / repo.replace("/", "__") / "commits.parquet"
        if not f.exists():
            raise SystemExit(f"no GitHub-stage commits for {repo}: {f}")
        known = set(pd.read_parquet(f, columns=["commit_hash"])["commit_hash"].str.lower())
        miss = g.loc[~g["commit_hash"].str.lower().isin(known), "commit_hash"]
        rows.append(pd.DataFrame({"full_name": repo, "commit_hash": miss, "reason": "no_github_stage_row"}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["full_name", "commit_hash", "reason"])


def no_identity(commits: pd.DataFrame, persons: pd.DataFrame) -> pd.DataFrame:
    """The commits of the list without a strict person in persons.parquet."""
    p = persons[persons["person_strict"].notna()]
    have = set(zip(p["full_name"], p["commit_hash"].astype(str).str.lower()))
    miss = commits[[(n, h.lower()) not in have for n, h in zip(commits["full_name"], commits["commit_hash"].astype(str))]]
    return miss[["full_name", "commit_hash"]].assign(reason="no_identity_record").reset_index(drop=True)


def read_commits(path: Path) -> pd.DataFrame:
    return (pd.read_parquet(path, columns=["full_name", "commit_hash"]) if path.suffix == ".parquet"
            else pd.read_csv(path, usecols=["full_name", "commit_hash"], dtype=str))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="step", required=True)
    c = sub.add_parser("contamination")
    c.add_argument("--corpus", type=Path, required=True)
    c.add_argument("--regimes", type=Path, required=True)
    c.add_argument("--out", type=Path, required=True)
    n = sub.add_parser("no-github-row")
    src = n.add_mutually_exclusive_group(required=True)
    src.add_argument("--corpus", type=Path)
    src.add_argument("--commits", type=Path, help="a Parquet or CSV commit list (full_name, commit_hash)")
    n.add_argument("--github-dir", type=Path, required=True)
    n.add_argument("--out", type=Path, required=True)
    i = sub.add_parser("no-identity")
    i.add_argument("--commits", type=Path, required=True, help="a Parquet or CSV commit list (full_name, commit_hash)")
    i.add_argument("--persons", type=Path, required=True, help="persons.parquet of analysis/identity/persons.py")
    i.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.step == "contamination":
        out, report = contamination(a.corpus, pd.read_csv(a.regimes, dtype=str, keep_default_na=False))
        out.to_csv(a.out, index=False)
        report.to_csv(a.out.with_name(a.out.stem + "_report.csv"), index=False)
        print(report.to_string(index=False))
        print(f"{len(out):,} commits in {out['full_name'].nunique()} repositories")
    elif a.step == "no-identity":
        persons = pd.read_parquet(a.persons, columns=["full_name", "commit_hash", "person_strict"])
        out = no_identity(read_commits(a.commits), persons)
        out.to_csv(a.out, index=False)
        print(f"{len(out):,} commits without a person in {out['full_name'].nunique()} repositories")
    else:
        out = no_github_row(a.corpus, a.github_dir, read_commits(a.commits) if a.commits else None)
        out.to_csv(a.out, index=False)
        print(f"{len(out):,} commits in {out['full_name'].nunique()} repositories")
    return 0


if __name__ == "__main__":
    sys.exit(main())
