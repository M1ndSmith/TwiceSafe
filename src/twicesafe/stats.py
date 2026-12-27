"""Duplication-rate summaries and Wilson score intervals."""

from __future__ import annotations

import math
from dataclasses import dataclass

Z_95 = 1.959963984540054


@dataclass(frozen=True)
class DuplicationSummary:
    duplicated: int
    trials: int
    rate: float
    low: float
    high: float
    upper_bound_only: bool
    note: str


def wilson_interval(successes: int, trials: int, z: float = Z_95) -> tuple[float, float]:
    if trials <= 0:
        raise ValueError("trials must be positive")
    if successes < 0 or successes > trials:
        raise ValueError("successes must be between 0 and trials")
    n = float(trials)
    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    centre = p + z2 / (2.0 * n)
    margin = z * math.sqrt((p * (1.0 - p) / n) + (z2 / (4.0 * n * n)))
    low = max(0.0, (centre - margin) / denom)
    high = min(1.0, (centre + margin) / denom)
    return low, high


def duplication_summary(*, duplicated: int, trials: int) -> DuplicationSummary:
    rate = duplicated / trials if trials else 0.0
    low, high = wilson_interval(duplicated, trials)
    upper_bound_only = duplicated == 0
    if upper_bound_only:
        note = (
            f"0 duplicates in {trials} trials; 95% Wilson upper bound {high:.4f}. "
            "This is not proof of safety."
        )
    else:
        note = (
            f"{duplicated} duplicates in {trials} trials; "
            f"95% Wilson interval [{low:.4f}, {high:.4f}]."
        )
    return DuplicationSummary(
        duplicated=duplicated,
        trials=trials,
        rate=rate,
        low=low,
        high=high,
        upper_bound_only=upper_bound_only,
        note=note,
    )
