"""Tune each model on developer-grouped folds within the training data.

Fit preprocessing separately for each split. Logistic regression also
selects a representative per correlation group. Refit the best configuration
on all training rows. RQ2_RF_JOBS sets the number of forest training threads.
"""
from __future__ import annotations

import os
from itertools import product

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold

from analysis.metric_groups import groups as metric_groups, medoids, spearman_abs

MODELS = ("lr", "rf", "xgb")


def configurations(grid: dict, model: str) -> list[dict]:
    spec = grid[model]
    keys = list(spec)
    return [dict(zip(keys, values)) for values in product(*(spec[k] for k in keys))]


def make_model(model: str, params: dict, seed: int):
    if model == "lr":
        return LogisticRegression(**params)
    if model == "rf":
        return RandomForestClassifier(**params, n_jobs=max(1, int(os.environ.get("RQ2_RF_JOBS", "1"))),
                                      random_state=seed)
    from xgboost import XGBClassifier
    return XGBClassifier(**params, n_jobs=1, random_state=seed, verbosity=0)


def fit_model(model: str, params: dict, seed: int, X: np.ndarray, y: np.ndarray):
    """Fit the model and use one prediction thread for random forests."""
    m = make_model(model, params, seed).fit(X, y)
    if model == "rf":
        m.n_jobs = 1
    return m


class Prep:
    """Learn transformations on training rows and apply them to any split."""

    def __init__(self, model: str, cols: list[str], X: pd.DataFrame, groups_cfg: dict, seed: int):
        self.model, self.cols = model, list(cols)
        if model == "lr" and len(self.cols) > 1:
            sample = X[self.cols].sample(n=min(len(X), groups_cfg["sample_size"]), random_state=seed)
            rho = spearman_abs(sample, min_periods=min(groups_cfg["min_periods"], max(50, len(sample) // 4)))
            lab = metric_groups(rho, groups_cfg["threshold"], groups_cfg["linkage"])
            self.cols = [c for c, is_medoid in zip(self.cols, medoids(rho, lab)) if is_medoid]
        self.med = X[self.cols].median()
        if model == "lr":
            Z = X[self.cols].fillna(self.med)
            self.mu, self.sd = Z.mean(), Z.std().replace(0, 1.0)

    def __call__(self, X: pd.DataFrame) -> np.ndarray:
        Z = X[self.cols]
        if self.model == "xgb":
            return Z.to_numpy(np.float32)
        Z = Z.fillna(self.med)
        if self.model == "lr":
            Z = (Z - self.mu) / self.sd
        return Z.to_numpy(np.float32)


def fit_tuned(model: str, cols: list[str], X: pd.DataFrame, y: np.ndarray, groups: np.ndarray, seed: int,
              cfg: dict) -> tuple[object, Prep, dict]:
    """(fitted model, its preprocessing, the chosen configuration)."""
    grid = configurations(cfg["grid"], model)
    gcfg, prep_seed = cfg["fold_metric_groups"], cfg["seed"]
    best, best_auc = grid[0], -1.0
    if len(grid) > 1 and len(set(groups)) >= cfg["inner_folds"]:
        splits = list(GroupKFold(n_splits=cfg["inner_folds"]).split(X, y, groups))
        for params in grid:
            scores, truth = [], []
            for tr, va in splits:
                prep = Prep(model, cols, X.iloc[tr], gcfg, prep_seed)
                m = fit_model(model, params, seed, prep(X.iloc[tr]), y[tr])
                scores.append(m.predict_proba(prep(X.iloc[va]))[:, 1])
                truth.append(y[va])
            auc = roc_auc_score(np.concatenate(truth), np.concatenate(scores))
            if auc > best_auc:
                best, best_auc = params, auc
    prep = Prep(model, cols, X, gcfg, prep_seed)
    return fit_model(model, best, seed, prep(X), y), prep, best
