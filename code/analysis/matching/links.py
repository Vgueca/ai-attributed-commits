"""Find eligible controls and distances for one repository.

Search the time-sorted controls within the allowed window. Size calipers
use the standard deviation across both groups. The rank-based design
applies them to ranks. The selected TSMD distance adds the time gap
divided by the window to the standardised size gap.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import rankdata


@dataclass
class Links:
    t: np.ndarray        # treated index per link
    c: np.ndarray        # control index per link
    d: np.ndarray        # distance per link
    n_treated: int
    n_control: int


def _pooled_sd(a: np.ndarray, b: np.ndarray) -> float:
    s = float(np.std(np.concatenate([a, b]), ddof=0))
    return s if s > 0 else 1.0


def _pooled_within_cov(Xt: np.ndarray, Xc: np.ndarray) -> np.ndarray:
    """MatchIt `pooled_cov`: centre each group on its mean, cov × (n−1)/(n−G)."""
    Z = np.vstack([Xt - Xt.mean(axis=0), Xc - Xc.mean(axis=0)])
    n = Z.shape[0]
    return np.atleast_2d(np.cov(Z, rowvar=False, ddof=1)) * (n - 1) / (n - 2)


def _rank_matrix(Xt: np.ndarray, Xc: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ranks over the stacked sample and MatchIt's tie-corrected rank covariance."""
    X = np.vstack([Xt, Xc])
    R = np.column_stack([rankdata(X[:, j], method="average") for j in range(X.shape[1])])
    V = np.atleast_2d(np.cov(R, rowvar=False, ddof=1))
    mult = np.std(np.arange(1, R.shape[0] + 1), ddof=1) / np.sqrt(np.diag(V))
    V = V * np.outer(mult, mult)
    return R[: len(Xt)], R[len(Xt):], V


def _inv(S: np.ndarray) -> np.ndarray:
    return np.linalg.inv(S) if np.linalg.det(S) > 1e-8 else np.linalg.pinv(S)


def build_links(t_time: np.ndarray, c_time: np.ndarray,
                t_cov: np.ndarray, c_cov: np.ndarray, *,
                window: float, caliper: float | None, distance: str | None) -> Links:
    """t_time/c_time: match_day_index; t_cov/c_cov: (n, p) non-time covariates on matching scale (p may be 0)."""
    nt, nc = len(t_time), len(c_time)
    p = t_cov.shape[1] if t_cov.ndim == 2 else 0
    if nt == 0 or nc == 0:
        e = np.array([], dtype=int)
        return Links(e, e, np.array([]), nt, nc)

    order = np.argsort(c_time, kind="stable")
    ct_sorted = c_time[order]
    lo = np.searchsorted(ct_sorted, t_time - window, side="left")
    hi = np.searchsorted(ct_sorted, t_time + window, side="right")
    counts = hi - lo
    T = np.repeat(np.arange(nt), counts)
    C = np.concatenate([order[a:b] for a, b in zip(lo, hi)]) if counts.sum() else np.array([], dtype=int)
    dt = np.abs(t_time[T] - c_time[C]).astype(float)

    keep = np.ones(T.size, dtype=bool)
    if p:
        if distance == "rank_mahalanobis":
            Rt, Rc, Vr = _rank_matrix(np.column_stack([t_time, t_cov]), np.column_stack([c_time, c_cov]))
            cal_t, cal_c = Rt[:, 1:], Rc[:, 1:]
        else:
            cal_t, cal_c = t_cov, c_cov
        sds = np.array([_pooled_sd(cal_t[:, j], cal_c[:, j]) for j in range(p)])
        dx = np.abs(cal_t[T] - cal_c[C]) / sds
        if caliper is not None:
            keep &= (dx <= caliper).all(axis=1)
        T, C, dt, dx = T[keep], C[keep], dt[keep], dx[keep]

    if not p:
        D = dt / _pooled_sd(t_time.astype(float), c_time.astype(float))
    elif distance == "timeaware_sum":
        D = dt / float(window) + dx.sum(axis=1)
    elif distance == "mahalanobis":
        Xt, Xc = np.column_stack([t_time, t_cov]).astype(float), np.column_stack([c_time, c_cov]).astype(float)
        Si = _inv(_pooled_within_cov(Xt, Xc))
        delta = Xt[T] - Xc[C]
        D = np.sqrt(np.einsum("ij,jk,ik->i", delta, Si, delta))
    elif distance == "rank_mahalanobis":
        Si = _inv(Vr)
        delta = Rt[T] - Rc[C]
        D = np.sqrt(np.einsum("ij,jk,ik->i", delta, Si, delta))
    else:
        raise ValueError(f"unknown distance {distance!r}")

    o = np.lexsort((C, T))  # Keep controls in index order for each AI commit.
    return Links(T[o], C[o], D[o], nt, nc)
