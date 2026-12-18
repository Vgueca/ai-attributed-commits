"""Assign complete pairs to evaluation folds.

The overlap setting splits pairs within repositories. The disjoint setting
keeps pairs connected by developer IDs together. In each repeat, assign
shuffled components to the fold with the fewest pairs so far.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.model_selection import KFold


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict = {}

    def find(self, a):
        self.parent.setdefault(a, a)
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def union(self, a, b) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def components(group_ai, group_control) -> list:
    """Component of every pair."""
    uf = UnionFind()
    for a, c in zip(group_ai, group_control):
        uf.union(a, c)
    return [uf.find(a) for a in group_ai]


def outer_folds(pairs: pd.DataFrame, evaluation: str, repeat: int, k: int, seed: int) -> np.ndarray:
    """Fold id of every pair."""
    fold = np.zeros(len(pairs), dtype=int)
    if evaluation == "author_overlap":
        for _, idx in pairs.groupby("full_name").indices.items():
            kf = KFold(n_splits=min(k, len(idx)), shuffle=True, random_state=seed + repeat)
            for f, (_, te) in enumerate(kf.split(idx)):
                fold[idx[te]] = f
        return fold
    if evaluation != "author_disjoint":
        raise ValueError(f"unknown evaluation {evaluation!r}")
    comp = components(pairs["group_ai"], pairs["group_control"])
    sizes = pd.Series(1, index=range(len(pairs))).groupby(comp).sum()
    rng = np.random.default_rng(seed + repeat)
    sequence = list(sizes.index[rng.permutation(len(sizes))])
    load = np.zeros(k)
    assign = {}
    for g in sequence:
        f = int(np.argmin(load))
        assign[g] = f
        load[f] += sizes[g]
    return np.array([assign[g] for g in comp])
