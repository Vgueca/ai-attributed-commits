"""Pool events across matched pairs and resample whole repositories.

Report the rate difference in percentage points and the ratio of rates.
Use the same draws for each definition. A draw with zero control events
contributes to the difference interval only.
"""
from __future__ import annotations

import numpy as np


def pooled_rd_rr(events: dict[str, tuple[np.ndarray, np.ndarray]], pairs: np.ndarray, b: int, seed: int) -> dict[str, dict]:
    """{definition: estimates}; `events` maps a definition to (AI events, control events) per repository, in the
    order of `pairs` (pairs per repository)."""
    n = np.asarray(pairs, float)
    k = len(n)
    idx = np.random.default_rng(seed).integers(0, k, size=(b, k))
    nb = n[idx].sum(1)

    def q(x: np.ndarray) -> tuple[float, float]:
        return float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))

    out = {}
    for name, (a, c) in events.items():
        a, c = np.asarray(a, float), np.asarray(c, float)
        pa, pc = a.sum() / n.sum(), c.sum() / n.sum()
        pab, pcb = a[idx].sum(1) / nb, c[idx].sum(1) / nb
        rr_b = pab[pcb > 0] / pcb[pcb > 0]
        out[name] = {"repos": k, "pairs": int(n.sum()), "ai_positive": int(a.sum()),
                     "control_positive_occurrences": int(c.sum()), "ai_rate": pa, "control_rate": pc,
                     "rd_pp": 100 * (pa - pc), "rd_pp_ci95": q(100 * (pab - pcb)),
                     "rr": pa / pc if pc > 0 else float("nan"),
                     "rr_ci95": q(rr_b) if len(rr_b) else (float("nan"), float("nan")),
                     "rr_zero_denominator_replicates": int((pcb == 0).sum())}
    return out
