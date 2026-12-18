"""Enumerate matching specifications for time (P0) and time plus size (P1).

The design ID encodes the window, distance, caliper, size scale and reuse cap.
Time-only matching omits size settings. Rank distances use ranks for the
caliper too, so no additional size transformation is needed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Optional

TIME = "match_day_index"

PROFILES: dict[str, tuple[str, ...]] = {
    "P0": (TIME,),
    "P1": (TIME, "Churn"),
}
WINDOWS: tuple[int, ...] = (7, 14, 30, 60)
CALIPERS: tuple[float, ...] = (0.1, 0.2, 0.25, 0.5, 0.75)
DISTANCES: tuple[str, ...] = ("timeaware_sum", "mahalanobis", "rank_mahalanobis")
CHURN_SCALES: tuple[str, ...] = ("log1p", "raw")
METHODS: tuple[tuple[str, int], ...] = (("optimal_capped", 3),)
EXPECTED_DESIGNS = 104


@dataclass(frozen=True)
class DesignSpec:
    profile: str
    window_days: int
    method: str
    method_param: int                 # reuse cap K
    distance: Optional[str] = None    # None for P0
    caliper_sd: Optional[float] = None
    churn_scale: Optional[str] = None  # None when the profile has no Churn or distance is rank-based

    @property
    def covariates(self) -> tuple[str, ...]:
        return PROFILES[self.profile]

    @property
    def design_id(self) -> str:
        parts = [self.profile, f"W{self.window_days}"]
        if self.distance is not None:
            parts += [{"timeaware_sum": "Dsum", "mahalanobis": "Dmah", "rank_mahalanobis": "Drank"}[self.distance],
                      f"C{self.caliper_sd:g}".replace(".", "p")]
        if self.churn_scale is not None:
            parts.append({"log1p": "Slog", "raw": "Sraw"}[self.churn_scale])
        parts.append(f"OPT{self.method_param}")
        return "_".join(parts)

    def as_dict(self) -> dict:
        return {"design_id": self.design_id, **asdict(self), "covariates": ",".join(self.covariates)}


def enumerate_designs() -> list[DesignSpec]:
    designs: list[DesignSpec] = []
    for profile, covs in PROFILES.items():
        has_other = len(covs) > 1
        for window in WINDOWS:
            for method, param in METHODS:
                if not has_other:
                    designs.append(DesignSpec(profile, window, method, param))
                    continue
                for distance in DISTANCES:
                    scales = CHURN_SCALES if distance != "rank_mahalanobis" else (None,)
                    for scale in scales:
                        for caliper in CALIPERS:
                            designs.append(DesignSpec(profile, window, method, param,
                                                      distance=distance, caliper_sd=caliper,
                                                      churn_scale=scale))
    ids = [d.design_id for d in designs]
    if len(ids) != len(set(ids)):
        raise AssertionError("design ids are not unique")
    if len(designs) != EXPECTED_DESIGNS:
        raise AssertionError(f"{len(designs)} designs, expected {EXPECTED_DESIGNS}")
    return designs


def candidate_designs(reuse_cap: int) -> list[DesignSpec]:
    """The designs diagnosed to choose the primary design: every design with the given reuse cap."""
    return [d for d in enumerate_designs() if d.method_param == reuse_cap]
