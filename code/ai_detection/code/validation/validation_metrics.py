"""Agreement and accuracy measures shared by the annotation and the jury: confusion matrices, Cohen's kappa,
Krippendorff's alpha, TP precision and recall with bootstrap CIs, and Wilson CIs."""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Iterable, Sequence

LABELS = ("TP", "FP", "UNCLEAR")
CONFIDENCES = ("high", "medium", "low")

DEFAULT_BOOTSTRAP_SEED = 20260609
DEFAULT_BOOTSTRAP_REPS = 10_000


def collapse(label: str) -> str:
    return (label or "").strip().upper()


def wilson_ci(successes: int, n: int, z: float = 1.959963984540054) -> tuple[float, float, float]:
    """Wilson 95% CI for a binomial proportion. Returns (point, low, high)."""
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return p, center - half, center + half


def fmt_pct(x: float) -> str:
    if isinstance(x, float) and math.isnan(x):
        return "  n/a "
    return f"{x * 100:>5.2f}%"


def empty_confusion() -> dict[str, dict[str, int]]:
    return {h: {l: 0 for l in LABELS} for h in LABELS}


def confusion_from_pairs(pairs: Iterable[tuple[str, str]]) -> dict[str, dict[str, int]]:
    cm = empty_confusion()
    for human_label, llm_label in pairs:
        cm[human_label][llm_label] += 1
    return cm


def cohen_kappa(cm: dict[str, dict[str, int]], labels: Sequence[str] = LABELS) -> float:
    n = sum(cm[h][l] for h in labels for l in labels)
    if n == 0:
        return float("nan")
    po = sum(cm[x][x] for x in labels) / n
    row_marg = {h: sum(cm[h].values()) / n for h in labels}
    col_marg = {l: sum(cm[h][l] for h in labels) / n for l in labels}
    pe = sum(row_marg[c] * col_marg[c] for c in labels)
    return (po - pe) / (1 - pe) if (1 - pe) else float("nan")


def class_metrics(cm: dict[str, dict[str, int]], label: str) -> dict[str, float | int]:
    tp = cm[label][label]
    fp = sum(cm[h][label] for h in LABELS if h != label)
    fn = sum(cm[label][l] for l in LABELS if l != label)
    precision = tp / (tp + fp) if (tp + fp) else float("nan")
    recall = tp / (tp + fn) if (tp + fn) else float("nan")
    f1 = (
        2 * precision * recall / (precision + recall)
        if (not math.isnan(precision) and not math.isnan(recall) and precision + recall)
        else float("nan")
    )
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "support_human": tp + fn,
        "predicted_llm": tp + fp,
    }


def macro_f1(cm: dict[str, dict[str, int]]) -> float:
    values = [class_metrics(cm, label)["f1"] for label in LABELS]
    finite = [v for v in values if isinstance(v, float) and not math.isnan(v)]
    return sum(finite) / len(finite) if finite else float("nan")


def evaluate_confusion(cm: dict[str, dict[str, int]]) -> dict[str, float | int | bool]:
    n = sum(cm[h][l] for h in LABELS for l in LABELS)
    if n == 0:
        return {"n": 0}

    correct = sum(cm[x][x] for x in LABELS)
    accuracy, acc_low, acc_high = wilson_ci(correct, n)
    tp_metrics = class_metrics(cm, "TP")
    tp_fp_count = cm["FP"]["TP"]
    tp_fp_error, tp_fp_low, tp_fp_high = wilson_ci(tp_fp_count, n)

    return {
        "n": n,
        "accuracy": accuracy,
        "accuracy_ci_low": acc_low,
        "accuracy_ci_high": acc_high,
        "cohen_kappa": cohen_kappa(cm),
        "macro_f1": macro_f1(cm),
        "tp_precision": tp_metrics["precision"],
        "tp_recall": tp_metrics["recall"],
        "tp_f1": tp_metrics["f1"],
        "tp_fp_error": tp_fp_error,
        "tp_fp_error_ci_low": tp_fp_low,
        "tp_fp_error_ci_high": tp_fp_high,
        "tp_fp_count": tp_fp_count,
        "disagreements": n - correct,
    }


BOOTSTRAP_METRICS = ("cohen_kappa", "macro_f1", "tp_precision", "tp_recall", "tp_f1")


def percentile_ci(values: list[float]) -> tuple[float, float]:
    values = sorted(v for v in values if not math.isnan(v))
    if not values:
        return float("nan"), float("nan")
    lo_index = math.floor(0.025 * (len(values) - 1))
    hi_index = math.ceil(0.975 * (len(values) - 1))
    return values[lo_index], values[hi_index]


def bootstrap_cis(
    pairs: Sequence[tuple[str, str]],
    *,
    reps: int = DEFAULT_BOOTSTRAP_REPS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> dict[str, tuple[float, float]]:
    """Percentile bootstrap CIs for non-binomial metrics."""
    if reps <= 0 or not pairs:
        return {metric: (float("nan"), float("nan")) for metric in BOOTSTRAP_METRICS}

    rng = random.Random(seed)
    n = len(pairs)
    samples = {metric: [] for metric in BOOTSTRAP_METRICS}
    for _ in range(reps):
        cm = empty_confusion()
        for _ in range(n):
            human_label, llm_label = pairs[rng.randrange(n)]
            cm[human_label][llm_label] += 1
        metrics = evaluate_confusion(cm)
        for metric in BOOTSTRAP_METRICS:
            samples[metric].append(float(metrics[metric]))
    return {metric: percentile_ci(values) for metric, values in samples.items()}


def joined_pairs(
    human: dict[tuple[str, str], dict[str, str]],
    llm: dict[tuple[str, str], dict[str, str]],
) -> tuple[list[tuple[str, str, str, tuple[str, str], dict[str, str], dict[str, str]]], dict[str, int]]:
    """Join human and LLM rows, returning valid comparable pairs plus counters."""
    pairs: list[tuple[str, str, str, tuple[str, str], dict[str, str], dict[str, str]]] = []
    counters = {
        "n_human_total": len(human),
        "n_human_labeled": 0,
        "n_unlabeled": 0,
        "n_missing_prediction": 0,
        "n_invalid_prediction": 0,
    }
    for key, hrow in human.items():
        human_label = collapse(hrow.get("reviewer_label", ""))
        if human_label not in LABELS:
            counters["n_unlabeled"] += 1
            continue
        counters["n_human_labeled"] += 1
        if key not in llm:
            counters["n_missing_prediction"] += 1
            continue
        lrow = llm[key]
        llm_label = collapse(lrow.get("llm_label", ""))
        if llm_label not in LABELS:
            counters["n_invalid_prediction"] += 1
            continue
        confidence = (lrow.get("llm_confidence", "") or "").strip().lower()
        pairs.append((human_label, llm_label, confidence, key, hrow, lrow))
    return pairs, counters


def evaluate_pairs(
    label_pairs: Sequence[tuple[str, str]],
    *,
    bootstrap_reps: int = DEFAULT_BOOTSTRAP_REPS,
    bootstrap_seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> dict[str, float | int | bool]:
    cm = confusion_from_pairs(label_pairs)
    metrics = evaluate_confusion(cm)
    if not metrics.get("n"):
        return metrics
    cis = bootstrap_cis(label_pairs, reps=bootstrap_reps, seed=bootstrap_seed)
    for metric, (low, high) in cis.items():
        metrics[f"{metric}_ci_low"] = low
        metrics[f"{metric}_ci_high"] = high
    return metrics


def krippendorff_alpha_nominal(pairs: list[tuple[str, str]]) -> float:
    """Krippendorff's alpha for two coders, nominal data, no missing values."""
    o = Counter()
    for a, b in pairs:
        o[(a, b)] += 1
        o[(b, a)] += 1
    n = 2 * len(pairs)
    totals = Counter()
    for (c, _), v in o.items():
        totals[c] += v
    d_o = sum(v for (c, k), v in o.items() if c != k) / n
    d_e = sum(totals[c] * totals[k] for c in totals for k in totals if c != k) / (n * (n - 1))
    return 1.0 if d_e == 0 else 1 - d_o / d_e
