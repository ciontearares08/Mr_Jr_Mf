"""Unit tests for crop metric rating thresholds (S4-37)."""

import math

import pytest

from api.crop.ratings import LIMITS, rate
from api.schemas.common import Rating


@pytest.mark.parametrize(
    ("metric", "value", "expected"),
    [
        # lai_at_flowering borders (Worst < 2, Poor < 3, Fair < 4, Good < 6, Great >= 6)
        ("lai_at_flowering", 0.0, Rating.worst),
        ("lai_at_flowering", 1.99, Rating.worst),
        ("lai_at_flowering", 2.0, Rating.poor),
        ("lai_at_flowering", 2.99, Rating.poor),
        ("lai_at_flowering", 3.0, Rating.fair),
        ("lai_at_flowering", 3.99, Rating.fair),
        ("lai_at_flowering", 4.0, Rating.good),
        ("lai_at_flowering", 5.99, Rating.good),
        ("lai_at_flowering", 6.0, Rating.great),
        ("lai_at_flowering", 7.0, Rating.great),
        # yield_t_ha borders (Worst < 4, Poor < 5.5, Fair < 7, Good < 9, Great >= 9)
        ("yield_t_ha", 0.0, Rating.worst),
        ("yield_t_ha", 3.99, Rating.worst),
        ("yield_t_ha", 4.0, Rating.poor),
        ("yield_t_ha", 5.49, Rating.poor),
        ("yield_t_ha", 5.5, Rating.fair),
        ("yield_t_ha", 6.99, Rating.fair),
        ("yield_t_ha", 7.0, Rating.good),
        ("yield_t_ha", 8.5, Rating.good),
        ("yield_t_ha", 8.99, Rating.good),
        ("yield_t_ha", 9.0, Rating.great),
        ("yield_t_ha", 10.5, Rating.great),
        # usable_water_pct borders (Worst < 25, Poor < 35, Fair < 50, Great >= 50)
        ("usable_water_pct", 0.0, Rating.worst),
        ("usable_water_pct", 24.99, Rating.worst),
        ("usable_water_pct", 25.0, Rating.poor),
        ("usable_water_pct", 34.99, Rating.poor),
        ("usable_water_pct", 35.0, Rating.fair),
        ("usable_water_pct", 49.99, Rating.fair),
        ("usable_water_pct", 50.0, Rating.great),
        ("usable_water_pct", 100.0, Rating.great),
    ],
)
def test_rate_boundaries(metric: str, value: float, expected: Rating) -> None:
    assert rate(metric, value) == expected


def test_yield_8_5_is_good() -> None:
    assert rate("yield_t_ha", 8.5) == Rating.good


def test_limits_contain_expected_metrics() -> None:
    assert set(LIMITS) == {"lai_at_flowering", "yield_t_ha", "usable_water_pct"}


@pytest.mark.parametrize("bad_value", [math.nan, math.inf, -math.inf, True])
def test_rate_rejects_non_finite_or_bool(bad_value: object) -> None:
    with pytest.raises(ValueError):
        rate("yield_t_ha", bad_value)  # type: ignore[arg-type]


def test_rate_rejects_unknown_metric() -> None:
    with pytest.raises(ValueError):
        rate("unknown_metric", 5.0)
