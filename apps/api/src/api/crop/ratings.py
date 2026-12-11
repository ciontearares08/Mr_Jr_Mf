"""Rate simulated crop metrics on a five-tier scale (S4-37)."""

from __future__ import annotations

import math

RATINGS: tuple[str, ...] = ("Worst", "Poor", "OK", "Good", "Great")

# Thresholds per metric:
# - "worst_max": upper bound (exclusive) for "Worst" (values < worst_max)
# - "poor_max": upper bound (exclusive) for "Poor" (values < poor_max)
# - "ok_max": upper bound (exclusive) for "OK" (values < ok_max)
# - "great_min": lower bound (inclusive) for "Great" (values >= great_min)
# Values in [ok_max, great_min) map to "Good".
LIMITS: dict[str, dict[str, float]] = {
    "lai_at_flowering": {
        "worst_max": 2.0,
        "poor_max": 3.0,
        "ok_max": 4.0,
        "great_min": 6.0,
    },
    "yield_t_ha": {
        "worst_max": 4.0,
        "poor_max": 5.5,
        "ok_max": 7.0,
        "great_min": 9.0,
    },
    "usable_water_pct": {
        "worst_max": 25.0,
        "poor_max": 35.0,
        "ok_max": 50.0,
        "great_min": 50.0,
    },
}


def rate(metric: str, value: float) -> str:
    """Return one of Worst, Poor, OK, Good, or Great for a metric value."""
    if metric not in LIMITS:
        supported = ", ".join(sorted(LIMITS))
        raise ValueError(f"Unknown metric {metric!r}. Expected one of: {supported}")

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f"Invalid numeric value {value!r} for metric {metric!r}")

    bounds = LIMITS[metric]
    v = float(value)

    if v < bounds["worst_max"]:
        return "Worst"
    if v < bounds["poor_max"]:
        return "Poor"
    if v < bounds["ok_max"]:
        return "OK"
    if v >= bounds["great_min"]:
        return "Great"
    return "Good"
