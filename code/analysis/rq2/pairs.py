"""Prepare the time-matched pairs and features used in RQ2.

Shuffle pairs and retain one per control before checking repository size.
Use the AI principal and control author for grouping, giving each unresolved
commit a separate ID.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from analysis.matching.corpus import iter_repos

PAIR_COLUMNS = ["full_name", "ai_commit", "control_commit", "group_ai", "group_control"]


def accepted_links(rq1: Path, run: str) -> pd.DataFrame:
    smp = pd.read_csv(rq1 / run / "sample_summary.csv")
    repos = set(smp.loc[smp["accepted"].astype(bool), "full_name"])
    pairs = pd.read_csv(rq1 / run / "matched_pairs.csv", dtype=str)
    pairs = pairs[pairs["full_name"].isin(repos)]
    return pairs.assign(ai_commit=pairs["ai_commit"].str.lower(), control_commit=pairs["control_commit"].str.lower())


def one_pair_per_control(links: pd.DataFrame, seed: int, min_pairs: int) -> pd.DataFrame:
    """Shuffle, keep the first link of every control, keep the repositories with at least `min_pairs` pairs."""
    p = links.sample(frac=1.0, random_state=seed).drop_duplicates(["full_name", "control_commit"])
    counts = p["full_name"].value_counts()
    keep = set(counts[counts >= min_pairs].index)
    return p[p["full_name"].isin(keep)].reset_index(drop=True)


def group_labels(pairs: pd.DataFrame, persons: pd.DataFrame) -> tuple[list[str], list[str]]:
    """Group of every AI commit (loose principal) and every control (loose person)."""
    per = persons.set_index(["full_name", "commit_hash"])

    def label(names, hashes, column: str) -> list[str]:
        key = pd.MultiIndex.from_arrays([names, hashes])
        v = per[column].reindex(key).to_numpy()
        return [f"p{int(x)}" if pd.notna(x) and x >= 0 else f"u:{n}:{h}" for x, n, h in zip(v, names, hashes)]

    return (label(pairs["full_name"], pairs["ai_commit"], "principal_loose"),
            label(pairs["full_name"], pairs["control_commit"], "person_loose"))


def build_pairs(rq1: Path, design: str, cfg_rq2: dict, persons: pd.DataFrame) -> pd.DataFrame:
    p = one_pair_per_control(accepted_links(rq1, design), cfg_rq2["seed"], cfg_rq2["min_unique_pairs"])
    p = p[["full_name", "ai_commit", "control_commit"]].reset_index(drop=True)
    p["group_ai"], p["group_control"] = group_labels(p, persons)
    return p[PAIR_COLUMNS]


def features(corpus: Path, pairs: pd.DataFrame, metrics: list[str]) -> pd.DataFrame:
    """The metrics of every paired commit (float32), one row per (full_name, commit_hash)."""
    need = {}
    for n, a, c in zip(pairs["full_name"], pairs["ai_commit"], pairs["control_commit"]):
        need.setdefault(n, set()).update((a, c))
    parts = []
    for repo, g in iter_repos(corpus, ["commit_hash", *metrics], only=set(need)):
        g = g.assign(commit_hash=g["commit_hash"].astype(str).str.lower())
        g = g[g["commit_hash"].isin(need[repo])]
        part = g[metrics].astype(np.float32)
        part.insert(0, "commit_hash", g["commit_hash"].to_numpy())
        part.insert(0, "full_name", repo)
        parts.append(part)
    out = pd.concat(parts, ignore_index=True).drop_duplicates(["full_name", "commit_hash"])
    missing = sum(len(v) for v in need.values()) - len(out)
    if missing:
        raise SystemExit(f"{missing} paired commits not found in the corpus")
    return out


def matrices(pairs: pd.DataFrame, feats: pd.DataFrame, metrics: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """X of the AI commits and of the controls, row i = pair i."""
    f = feats.set_index(["full_name", "commit_hash"])[metrics]
    xa = f.reindex(pd.MultiIndex.from_arrays([pairs["full_name"], pairs["ai_commit"]])).reset_index(drop=True)
    xc = f.reindex(pd.MultiIndex.from_arrays([pairs["full_name"], pairs["control_commit"]])).reset_index(drop=True)
    return xa, xc
