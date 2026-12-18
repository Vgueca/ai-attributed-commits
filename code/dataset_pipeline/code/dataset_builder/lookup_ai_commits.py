#!/usr/bin/env python3
"""STEP 3b: mark the detector's AI-attributed commits in a repository's dataset.

Reads the repository's detection details (``<owner>_<repo>__<digest>.csv``, written by
``ai_detection/code/run_detection.py``) and adds two columns to the dataset:
  explicit_ai_used   1 when the detector's state of the commit is accepted (default: state 1, HCA), else 0;
  ai_keywords        the detector's rule ids for that commit ("[]" otherwise).
The final AI label of the study (which adds the PR channel and the jury's verdicts on candidates) is built
later by ``analysis/labels/assemble_labels.py``.

A details file that exists but has no accepted row is valid (a repository may enter the study through the
PR channel alone). A missing or unreadable details file is an error.

Environment: AI_DETAILS_ACCEPTED_STATES (default "1"), a comma-separated list of accepted states.

Usage:
    python lookup_ai_commits.py --input dataset.csv --output dataset_with_ai.csv \
        --details-dir DETECTION/details --repo-name owner/repo
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pandas as pd

HASH_COLUMNS = ("commit_hash", "commit_id", "hash")


def accepted_states() -> set[str]:
    raw = os.environ.get("AI_DETAILS_ACCEPTED_STATES", "1")
    return {s.strip() for s in raw.split(",") if s.strip()}


def details_file(details_dir: Path, owner: str, repo: str) -> Path | None:
    """The repository's details file, or None. Two files for one repository are two scans: an error."""
    matches = sorted({*details_dir.glob(f"{owner}_{repo}__*.csv"), *details_dir.glob(f"{owner}-{repo}__*.csv")})
    if len(matches) > 1:
        raise RuntimeError(f"multiple AI-detail files for {owner}/{repo} in {details_dir}: "
                           f"{[m.name for m in matches]}")
    return matches[0] if matches else None


def load_ai_details(details_dir: Path, owner: str, repo: str) -> tuple[set[str], dict[str, str]]:
    """(commit hashes in an accepted state, {hash: rule ids}). Raises when the file is missing or unreadable."""
    path = details_file(details_dir, owner, repo)
    if path is None:
        raise RuntimeError(f"no AI-detail file for {owner}/{repo} in {details_dir}")
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
    except Exception as e:  # an unreadable file must not become a dataset without AI commits
        raise RuntimeError(f"cannot read AI details {path}: {e}") from e
    if len(df.columns) and "ai_state" not in df.columns:
        raise RuntimeError(f"{path} has no ai_state column")
    if df.empty:
        return set(), {}
    df = df[df["ai_state"].str.strip().isin(accepted_states())]
    hashes = {h.strip() for h in df["commit_hash"] if h.strip()}
    keywords = {h.strip(): r for h, r in zip(df["commit_hash"], df.get("ai_rules", [""] * len(df)))}
    return hashes, keywords


def process_dataset(input_csv: str, output_csv: str, details_dir: str, repo_name: str,
                    verbose: bool = True) -> pd.DataFrame:
    df = pd.read_csv(input_csv, low_memory=False)
    owner, repo = repo_name.split("/", 1) if "/" in repo_name else ("", repo_name)
    hashes, keywords = load_ai_details(Path(details_dir), owner, repo)
    hash_col = next((c for c in HASH_COLUMNS if c in df.columns), None)
    if hash_col is None:
        raise RuntimeError(f"{input_csv} has no commit hash column")
    h = df[hash_col].astype(str).str.strip()
    df["explicit_ai_used"] = h.isin(hashes).astype(int)
    df["ai_keywords"] = [keywords.get(x, "[]") if x in hashes else "[]" for x in h]
    df.to_csv(output_csv, index=False)
    if verbose:
        n = int(df["explicit_ai_used"].sum())
        print(f"[lookup_ai_commits] {owner}/{repo}: {n:,} of {len(df):,} commits AI-attributed "
              f"(states {sorted(accepted_states())})")
    return df


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", "-i", required=True)
    ap.add_argument("--output", "-o", required=True)
    ap.add_argument("--details-dir", "-d", required=True)
    ap.add_argument("--repo-name", "-r", required=True, help="owner/repo")
    ap.add_argument("--quiet", "-q", action="store_true")
    a = ap.parse_args()
    if not Path(a.input).exists():
        print(f"Error: input file not found: {a.input}", file=sys.stderr)
        return 1
    try:
        process_dataset(a.input, a.output, a.details_dir, a.repo_name, verbose=not a.quiet)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
