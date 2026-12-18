"""Score both members of each held-out pair.

Compute AUROC within each repository, then average with equal repository
weights. The identity baseline uses training counts and no commit metrics.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from analysis.outcome_metrics import CONCEPT_METRICS
from analysis.rq2.models import fit_tuned
from dataset_pipeline.code.metrics.taxonomy import category

FAMILIES = ("size_diffusion", "author_experience", "file_history", "code_complexity", "lexical_style",
            "comments_formatting_layout")


def family(metric: str) -> str:
    """The metric family; history and experience is split into the author's experience and the file history."""
    f = category(metric)
    if f == "history_experience":
        return "author_experience" if metric in CONCEPT_METRICS["experience"] else "file_history"
    return f


def feature_sets(metrics: list[str]) -> dict[str, list[str]]:
    """all; one set per family; all_minus_<family> (in the order of `metrics`)."""
    fam = {m: family(m) for m in metrics}
    out = {"all": list(metrics)}
    out.update({f: [m for m in metrics if fam[m] == f] for f in FAMILIES})
    out.update({f"all_minus_{f}": [m for m in metrics if fam[m] != f] for f in FAMILIES})
    return out


def oof_scores(pairs: pd.DataFrame, xa: pd.DataFrame, xc: pd.DataFrame, fold: np.ndarray, cols: list[str],
               model: str, repeat: int, cfg: dict) -> dict:
    """{"s_ai", "s_ct": scores per pair; "params": chosen configuration per fold}."""
    s_ai, s_ct = np.full(len(pairs), np.nan), np.full(len(pairs), np.nan)
    chosen = []
    ga, gc = pairs["group_ai"].to_numpy(), pairs["group_control"].to_numpy()
    seed = cfg["seed"] + repeat
    for f in range(cfg["folds"]):
        te, tr = fold == f, fold != f
        if te.sum() == 0:
            continue
        ytr = np.r_[np.ones(tr.sum()), np.zeros(tr.sum())]
        gtr = np.r_[ga[tr], gc[tr]].astype(str)
        if model == "identity":
            share = pd.Series(ytr).groupby(gtr).agg(["sum", "size"])
            prior = (share["sum"] + 1) / (share["size"] + 2)
            base = ytr.mean()
            s_ai[te] = [prior.get(str(g), base) for g in ga[te]]
            s_ct[te] = [prior.get(str(g), base) for g in gc[te]]
            continue
        Xtr = pd.concat([xa[tr], xc[tr]], ignore_index=True)
        m, prep, params = fit_tuned(model, cols, Xtr, ytr, gtr, seed, cfg)
        chosen.append({"fold": f, **params})
        s_ai[te] = m.predict_proba(prep(xa[te]))[:, 1]
        s_ct[te] = m.predict_proba(prep(xc[te]))[:, 1]
    return {"s_ai": s_ai, "s_ct": s_ct, "params": chosen}


def per_repository(pairs: pd.DataFrame, s_ai: np.ndarray, s_ct: np.ndarray) -> pd.DataFrame:
    """AUROC and pairs of every repository whose pairs all have scores."""
    rows = []
    for repo, idx in pairs.groupby("full_name").indices.items():
        sc = np.r_[s_ai[idx], s_ct[idx]]
        if not np.isfinite(sc).all():
            continue
        y = np.r_[np.ones(len(idx)), np.zeros(len(idx))]
        rows.append({"full_name": repo, "pairs": len(idx), "auroc": roc_auc_score(y, sc)})
    return pd.DataFrame(rows, columns=["full_name", "pairs", "auroc"])


def measures(repo: pd.DataFrame, B: int, seed: int) -> dict:
    """Macro AUROC with a repository-bootstrap 95% interval; `repo` from per_repository (or its mean over
    repeats: auroc per repository)."""
    if repo.empty:
        return {"repos_scored": 0, "auroc_macro": np.nan, "auroc_ci95_low": np.nan, "auroc_ci95_high": np.nan}
    auc = repo["auroc"].to_numpy(float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(auc), (B, len(auc)))
    boots = auc[idx].mean(axis=1)
    return {"repos_scored": len(auc), "auroc_macro": float(auc.mean()),
            "auroc_ci95_low": float(np.quantile(boots, 0.025)), "auroc_ci95_high": float(np.quantile(boots, 0.975))}
