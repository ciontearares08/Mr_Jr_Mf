"""Rate simulated crop metrics on a five-tier scale (S4-37)."""

from __future__ import annotations

import math

from api.schemas.common import Rating

# Thresholds per metric:
# - "worst_max": upper bound (exclusive) for "Worst" (values < worst_max)
# - "poor_max": upper bound (exclusive) for "Poor" (values < poor_max)
# - "fair_max": upper bound (exclusive) for "Fair" (values < fair_max)
# - "great_min": lower bound (inclusive) for "Great" (values >= great_min)
# Values in [fair_max, great_min) map to "Good". For usable_water_pct
# fair_max equals great_min, so that metric has no "Good": the plan rates
# 50 to 100 % as Great, and the soil water alert (S5-38) starts below 50 %.
LIMITS: dict[str, dict[str, float]] = {
    "lai_at_flowering": {
        "worst_max": 2.0,
        "poor_max": 3.0,
        "fair_max": 4.0,
        "great_min": 6.0,
    },
    "yield_t_ha": {
        "worst_max": 4.0,
        "poor_max": 5.5,
        "fair_max": 7.0,
        "great_min": 9.0,
    },
    "usable_water_pct": {
        "worst_max": 25.0,
        "poor_max": 35.0,
        "fair_max": 50.0,
        "great_min": 50.0,
    },
}


def rate(metric: str, value: float) -> Rating:
    """Return the rating of a metric value, from Rating.worst to Rating.great.

    The overview uses it as is, for example `rating=rate("yield_t_ha", 8.5)`.
    """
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
        return Rating.worst
    if v < bounds["poor_max"]:
        return Rating.poor
    if v < bounds["fair_max"]:
        return Rating.fair
    if v >= bounds["great_min"]:
        return Rating.great
    return Rating.good
