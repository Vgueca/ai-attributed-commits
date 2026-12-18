"""Outcome metrics: the 451 metrics of the pipeline, their concept families, and the metrics each matching
profile answers."""
from __future__ import annotations

from dataset_pipeline.code.metrics.registry import ALL_METRICS_LIST, SIZE_DIFFUSION_METRICS

METRICS: tuple[str, ...] = tuple(ALL_METRICS_LIST)

# A concept a profile matches on is never an outcome of that profile.
CONCEPT_METRICS: dict[str, frozenset[str]] = {
    "size": frozenset(SIZE_DIFFUSION_METRICS),                     # the 56 size and diffusion metrics
    "experience": frozenset({"EXP", "REXP", "NormREXP", "SEXP", "AvgSEXPPerSubsystem", "MaxSEXPPerSubsystem",
                             "MinSEXPPerSubsystem", "StdSEXPPerSubsystem"}),
}
PROFILE_CONCEPTS: dict[str, tuple[str, ...]] = {"P0": (), "P1": ("size",)}


def metric_columns(columns) -> list[str]:
    """The metric columns present, in the given order."""
    known = set(METRICS)
    return [c for c in columns if c in known]


def outcomes_for(profile: str, metrics: list[str]) -> list[str]:
    """Size metrics are answered by the profile that does not match on size (TMD: P0); every other metric by
    the profile that matches on size (TSMD: P1). Matched concepts are never outcomes."""
    concepts = PROFILE_CONCEPTS[profile]
    matched = set().union(*(CONCEPT_METRICS[c] for c in concepts)) if concepts else set()
    size = CONCEPT_METRICS["size"]
    pool = [m for m in metrics if m in size] if "size" not in concepts else [m for m in metrics if m not in size]
    return [m for m in pool if m not in matched]


def question_for(profile: str) -> str:
    return "TSMD" if "size" in PROFILE_CONCEPTS[profile] else "TMD"
