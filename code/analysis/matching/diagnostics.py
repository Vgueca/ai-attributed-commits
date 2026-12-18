"""Measure retention, reuse and covariate balance per repository and design.

Run this before selecting the two study designs. Use --designs to inspect
specific designs or --block-index and --block-count to split the work.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from analysis import settings as S

from . import balance as B
from .corpus import iter_repos
from .designs import TIME, DesignSpec, candidate_designs, enumerate_designs
from .links import Links, build_links
from .methods import optimal_capped

CANDIDATES = {"time": TIME, "churn_log1p": "Churn", "churn_raw": "Churn", "EXP": "EXP", "REXP": "REXP"}
COVARIATE_COLUMNS = [TIME, "Churn", "EXP", "REXP"]


def arms(g: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(treated, control) masks from `arm`; excluded rows are in neither."""
    arm = g["arm"].astype(str).to_numpy()
    bad = set(arm) - {"ai", "control", "excluded"}
    if bad:
        raise ValueError(f"unknown arm values: {sorted(bad)}")
    return arm == "ai", arm == "control"


def _scaled(values: np.ndarray, name: str, churn_scale: str | None) -> np.ndarray:
    if name == "Churn" and churn_scale == "log1p":
        return np.log1p(np.clip(values, 0, None))
    return values


def check_invariants(L, links: list[tuple[int, int]], spec: DesignSpec) -> None:
    """Every link eligible (window and calipers); one control per treated commit; reuse cap respected."""
    if not links:
        return
    lt, lc = np.asarray(links, dtype=np.int64).T
    keys = lt * L.n_control + lc
    if np.unique(keys).size != keys.size:
        raise AssertionError("duplicate link")
    if not np.isin(keys, L.t.astype(np.int64) * L.n_control + L.c).all():
        raise AssertionError("link outside the eligible set")
    per_t = np.bincount(lt).max()
    per_c = np.bincount(lc).max()
    cap_t, cap_c = 1, spec.method_param
    if per_t > cap_t or per_c > cap_c:
        raise AssertionError(f"caps violated: per treated {per_t} > {cap_t} or per control {per_c} > {cap_c}")


def run_design_on_repo(g: pd.DataFrame, spec: DesignSpec, return_links: bool = False,
                       same_person: np.ndarray | None = None):
    """Diagnostics of one design on one repository.

    With `return_links`, also returns the matched links as rows of `g`: (rec, treated_rows, control_rows)
    with one entry per link, which the outcome stage needs. With `same_person` (one code per row of `g`), a
    link is eligible only if the AI commit and the control have the same code (same-author designs)."""
    ai, ctrl = arms(g)
    n_ai_all = int(ai.sum())
    rec: dict = {"design_id": spec.design_id, "n_ai_all": n_ai_all, "n_control_all": int(ctrl.sum())}
    covs = list(spec.covariates)
    others = [c for c in covs if c != TIME]
    X = np.column_stack([_scaled(g[c].to_numpy(float), c, spec.churn_scale) for c in covs])
    finite = np.isfinite(X).all(axis=1)
    t_rows, c_rows = np.where(ai & finite)[0], np.where(ctrl & finite)[0]
    rec["n_ai_usable"] = int(t_rows.size)
    if t_rows.size == 0 or c_rows.size == 0:
        rec = {**rec, "status": "empty", "n_ai_matched": 0, "retention": 0.0}
        return (rec, np.array([], dtype=int), np.array([], dtype=int)) if return_links else rec

    L = build_links(X[t_rows, 0], X[c_rows, 0], X[t_rows, 1:], X[c_rows, 1:],
                    window=spec.window_days, caliper=spec.caliper_sd,
                    distance=spec.distance if others else None)
    if same_person is not None:
        keep = same_person[t_rows][L.t] == same_person[c_rows][L.c]
        L = Links(L.t[keep], L.c[keep], L.d[keep], L.n_treated, L.n_control)
    links = optimal_capped(L, max_reuse=spec.method_param)
    check_invariants(L, links, spec)
    wt_u, wc_u = B.matched_set_weights(t_rows.size, c_rows.size, links)
    n_sets = int((wt_u > 0).sum())
    # weights on the full arms (rows unusable by the design weigh 0)
    t_all, c_all = np.where(ai)[0], np.where(ctrl)[0]
    wt = np.zeros(t_all.size)
    wc = np.zeros(c_all.size)
    wt[np.searchsorted(t_all, t_rows)] = wt_u
    wc[np.searchsorted(c_all, c_rows)] = wc_u

    n_matched = int((wt > 0).sum())
    rec.update(status="ok", n_ai_matched=n_matched, retention=n_matched / n_ai_all if n_ai_all else 0.0,
               n_sets=n_sets, n_links=len(links), n_controls_used=int((wc > 0).sum()),
               n_eligible_links=int(L.t.size))
    if links:
        lt, lc = np.asarray(links, dtype=np.int64).T
        uses = np.bincount(lc, minlength=c_rows.size)
        uses = uses[uses > 0]
        per_t = np.bincount(lt, minlength=t_rows.size)
        per_t = per_t[per_t > 0]
        dd = np.abs(X[t_rows, 0][lt] - X[c_rows, 0][lc])
        keys_l = L.t.astype(np.int64) * L.n_control + L.c          # ascending: links sorted by (t, c)
        pos = np.searchsorted(keys_l, lt * L.n_control + lc)
        rec.update(reuse_max=int(uses.max()), reuse_p95=float(np.percentile(uses, 95)),
                   controls_per_treated_mean=float(per_t.mean()), controls_per_treated_max=int(per_t.max()),
                   ess_controls=B.effective_sample_size(wc), dday_mean=float(dd.mean()),
                   dday_median=float(np.median(dd)), dday_p95=float(np.percentile(dd, 95)),
                   dday_max=float(dd.max()), total_distance=float(L.d[pos].sum()))

    for label, col in CANDIDATES.items():
        x = g[col].to_numpy(float)
        if label == "churn_log1p":
            x = np.log1p(np.clip(x, 0, None))
        b = B.covariate_balance(x[t_all], x[c_all], wt, wc) if n_matched else {"asmd": np.nan, "var_ratio": np.nan, "ks": np.nan}
        for k, v in b.items():
            rec[f"{k}_{label}"] = v

    own_primary = ["time" if c == TIME else ("churn_log1p" if c == "Churn" else c) for c in covs]
    own_raw = ["time" if c == TIME else ("churn_raw" if c == "Churn" else c) for c in covs]
    rec["max_asmd_own"] = float(np.max([rec[f"asmd_{c}"] for c in own_primary])) if n_matched else np.nan
    rec["max_asmd_own_raw_churn"] = float(np.max([rec[f"asmd_{c}"] for c in own_raw])) if n_matched else np.nan
    if return_links:
        lt, lc = (np.asarray(links, dtype=np.int64).T if links else (np.array([], dtype=np.int64),) * 2)
        return rec, t_rows[lt], c_rows[lc]
    return rec


def run_block(cache: Path, out_dir: Path, designs: list[DesignSpec], *, only: set[str] | None = None,
              excluded: pd.DataFrame | None = None) -> Path:
    """Every design on every repository. Commits in `excluded` (full_name, commit_hash) leave both arms first, as
    in `analysis/rq1/run.py --exclusions`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    t0 = time.time()
    columns = ["commit_hash", "arm", *COVARIATE_COLUMNS]
    drop_by_repo = ({} if excluded is None else
                    {k: set(v.str.lower()) for k, v in excluded.groupby("full_name")["commit_hash"]})
    for n_repo, (repo, g) in enumerate(iter_repos(cache, columns, only=only), 1):
        r0 = time.time()
        if repo in drop_by_repo:
            g = g[~g["commit_hash"].astype(str).str.lower().isin(drop_by_repo[repo])].reset_index(drop=True)
        for spec in designs:
            s = time.perf_counter()
            try:
                rec = run_design_on_repo(g, spec)
            except Exception as exc:  # recorded, never silently skipped
                rec = {"design_id": spec.design_id, "status": f"error:{type(exc).__name__}:{exc}"}
            rec["full_name"] = repo
            rec["seconds"] = time.perf_counter() - s
            rows.append(rec)
        print(f"[{n_repo}] {repo} rows={len(g)} designs={len(designs)} {time.time() - r0:.1f}s "
              f"total={time.time() - t0:.0f}s", flush=True)
    df = pd.DataFrame(rows)
    path = out_dir / "repo_diagnostics.csv"
    tmp = path.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(path)
    (out_dir / "block_meta.json").write_text(json.dumps({
        "designs": [d.design_id for d in designs], "repositories": int(df.full_name.nunique()) if len(df) else 0,
        "rows": int(len(df)), "errors": int(df.status.astype(str).str.startswith("error").sum()) if len(df) else 0,
        "wall_seconds": time.time() - t0}, indent=2))
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--block-index", type=int, default=0)
    ap.add_argument("--block-count", type=int, default=1)
    ap.add_argument("--designs", nargs="*", default=None, help="explicit design ids (overrides blocks)")
    ap.add_argument("--repos", nargs="*", default=None)
    ap.add_argument("--settings", type=Path, default=None)
    ap.add_argument("--exclusions", type=Path, nargs="+", default=None,
                    help="CSV files (full_name, commit_hash) of commits that leave both arms, as in RQ1")
    args = ap.parse_args()
    if args.designs:
        wanted = set(args.designs)
        designs = [d for d in enumerate_designs() if d.design_id in wanted]
    else:
        designs = candidate_designs(S.get(S.load(args.settings), "matching.reuse_cap"))
        designs = designs[args.block_index::args.block_count]
    out = args.out / f"block_{args.block_index:04d}" if not args.designs else args.out
    excluded = (pd.concat([pd.read_csv(f, usecols=["full_name", "commit_hash"], dtype=str) for f in args.exclusions],
                          ignore_index=True) if args.exclusions else None)
    run_block(args.cache, out, designs, only=set(args.repos) if args.repos else None, excluded=excluded)
    (out / "SUCCESS").write_text("ok\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
