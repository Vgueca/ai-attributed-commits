"""Maximise the number of matches, then minimise total distance.

Each control gets one slot per allowed use. A dummy slot allows an unmatched
commit at a cost higher than any complete set of real links.
"""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching

from .links import Links


def optimal_capped(L: Links, *, max_reuse: int) -> list[tuple[int, int]]:
    nt, nc, K = L.n_treated, L.n_control, max_reuse
    if nt == 0:
        return []
    real = L.d + 1.0  # Sparse matching drops zero-cost entries.
    big = float(nt) * (float(real.max()) if real.size else 1.0) + 1.0
    # link l -> K consecutive entries (row t_l, column c_l + k*nc), k = 0..K-1;
    # then one dummy column per treated.
    rows = np.concatenate([np.repeat(L.t, K), np.arange(nt)])
    cols = np.concatenate([(L.c[:, None] + nc * np.arange(K)[None, :]).ravel(), K * nc + np.arange(nt)])
    vals = np.concatenate([np.repeat(real, K), np.full(nt, big)])
    A = csr_matrix((vals, (rows, cols)), shape=(nt, K * nc + nt))
    r, c = min_weight_full_bipartite_matching(A)
    return sorted((int(i), int(j % nc)) for i, j in zip(r, c) if j < K * nc)
