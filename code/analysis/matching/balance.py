"""Measure covariate balance after matching.

In 1:1 matching, a control's weight is its number of uses. ASMD divides
the absolute weighted mean difference by the unmatched AI group's sample
standard deviation, using a pooled scale when that deviation is near zero.
Variance ratios and weighted KS distances are additional diagnostics.
"""

from __future__ import annotations

import numpy as np

EPS = np.sqrt(np.finfo(float).eps)


def matched_set_weights(n_treated: int, n_control: int,
                        pairs: list[tuple[int, int]]) -> tuple[np.ndarray, np.ndarray]:
    """ATT weights from (treated_index, control_index) links of the matched sets."""
    wt = np.zeros(n_treated)
    wc = np.zeros(n_control)
    if not pairs:
        return wt, wc
    t_idx = np.fromiter((p[0] for p in pairs), dtype=int, count=len(pairs))
    c_idx = np.fromiter((p[1] for p in pairs), dtype=int, count=len(pairs))
    k = np.bincount(t_idx, minlength=n_treated).astype(float)
    wt[k > 0] = 1.0
    np.add.at(wc, c_idx, 1.0 / k[t_idx])
    return wt, wc


def _wmean(x: np.ndarray, w: np.ndarray) -> float:
    s = w.sum()
    return float((w * x).sum() / s) if s > 0 else float("nan")


def _wvar(x: np.ndarray, w: np.ndarray) -> float:
    s = w.sum()
    if s <= 0:
        return float("nan")
    m = (w * x).sum() / s
    denom = s - (w ** 2).sum() / s
    return float((w * (x - m) ** 2).sum() / denom) if denom > 0 else float("nan")


def _finite(x: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ok = np.isfinite(x)
    return x[ok], w[ok]


def asmd_att(xt: np.ndarray, xc: np.ndarray, wt: np.ndarray, wc: np.ndarray) -> float:
    """ASMD of one covariate: weighted means, treated-arm SD of the unmatched sample."""
    xt_all = xt[np.isfinite(xt)]
    xc_all = xc[np.isfinite(xc)]
    a, aw = _finite(xt, wt)
    b, bw = _finite(xc, wc)
    if aw.sum() <= 0 or bw.sum() <= 0 or xt_all.size == 0:
        return float("nan")
    diff = abs(_wmean(a, aw) - _wmean(b, bw))
    sd = float(xt_all.std(ddof=1)) if xt_all.size >= 2 else float("nan")
    if (not np.isfinite(sd) or sd < EPS) and xt_all.size >= 2 and xc_all.size >= 2:
        n1, n0 = xt_all.size, xc_all.size
        sd = float(np.sqrt(((n1 - 1) * xt_all.var(ddof=1) + (n0 - 1) * xc_all.var(ddof=1)) / (n1 + n0 - 2)))
    if not np.isfinite(sd) or sd < EPS:
        return 0.0 if diff <= EPS else float("inf")
    return diff / sd


def variance_ratio(xt: np.ndarray, xc: np.ndarray, wt: np.ndarray, wc: np.ndarray) -> float:
    a, aw = _finite(xt, wt)
    b, bw = _finite(xc, wc)
    vt, vc = _wvar(a, aw), _wvar(b, bw)
    if not (np.isfinite(vt) and np.isfinite(vc)) or vc <= 0:
        return float("nan")
    return vt / vc


def ks_statistic(xt: np.ndarray, xc: np.ndarray, wt: np.ndarray, wc: np.ndarray) -> float:
    a, aw = _finite(xt, wt)
    b, bw = _finite(xc, wc)
    if aw.sum() <= 0 or bw.sum() <= 0:
        return float("nan")
    grid = np.unique(np.concatenate([a[aw > 0], b[bw > 0]]))
    oa, ob = np.argsort(a, kind="stable"), np.argsort(b, kind="stable")
    ca = np.cumsum(aw[oa]) / aw.sum()
    cb = np.cumsum(bw[ob]) / bw.sum()
    fa = np.concatenate([[0.0], ca])[np.searchsorted(a[oa], grid, side="right")]
    fb = np.concatenate([[0.0], cb])[np.searchsorted(b[ob], grid, side="right")]
    return float(np.max(np.abs(fa - fb))) if grid.size else float("nan")


def effective_sample_size(w: np.ndarray) -> float:
    """Kish ESS, (sum w)^2 / sum w^2 (cobalt)."""
    w = w[w > 0]
    return float(w.sum() ** 2 / (w ** 2).sum()) if w.size else 0.0


def covariate_balance(xt: np.ndarray, xc: np.ndarray, wt: np.ndarray, wc: np.ndarray) -> dict:
    return {"asmd": asmd_att(xt, xc, wt, wc),
            "var_ratio": variance_ratio(xt, xc, wt, wc),
            "ks": ks_statistic(xt, xc, wt, wc)}
