"""Unit tests for the soil water alert rules (S5-38). They need no database."""

import datetime

import pytest

from api.alerts.rules import (
    LayerLimits,
    SoilWaterDay,
    soil_water_low,
    waterlogging,
)
from api.schemas.common import FloatRange
from api.schemas.overview import AlertSeverity
from api.schemas.timeline import TimelineDay

DEMO = datetime.date(2026, 5, 1)
# The root zone holds 200 mm above LL15, so 100 mm is 50 %
AVAILABLE_MM = 200.0
# DUL 0.30 and SAT 0.45 give a limit of 0.30 + 0.8 * 0.15 = 0.42
LAYERS = [LayerLimits(dul=0.30, sat=0.45)] * 3


def day_on(offset: int) -> datetime.date:
    return DEMO + datetime.timedelta(days=offset)


def timeline_day(offset: int, paw_mm: float) -> TimelineDay:
    def same(value: float) -> FloatRange:
        return FloatRange(min=value, median=value, max=value)

    return TimelineDay(
        date=day_on(offset),
        stage_code="StemElongation",
        zadoks=31,
        lai=same(3.0),
        biomass=same(5000.0),
        grain_yield=same(0.0),
        paw=same(paw_mm),
    )


def wet_day(offset: int, top: float) -> SoilWaterDay:
    return SoilWaterDay(date=day_on(offset), sw=[top, 0.30, 0.30, 0.25])


def test_a_dry_fortnight_gives_one_alert() -> None:
    days = [timeline_day(i, 80.0) for i in range(14)]

    alerts = soil_water_low(days, AVAILABLE_MM, DEMO)

    assert alerts == [
        {
            "type": "soil_water_low",
            "severity": AlertSeverity.warning,
            "start_date": day_on(0),
            "end_date": day_on(13),
            "value": 40.0,
        }
    ]


def test_one_day_below_25_pct_makes_it_critical() -> None:
    days = [timeline_day(1, 90.0), timeline_day(2, 40.0), timeline_day(3, 90.0)]

    [alert] = soil_water_low(days, AVAILABLE_MM, DEMO)

    assert alert["severity"] == AlertSeverity.critical
    assert alert["value"] == 20.0


def test_the_borders_are_not_below_the_limits() -> None:
    # 100 mm is 50 % (no alert), 50 mm is 25 % (a warning, not critical)
    assert soil_water_low([timeline_day(0, 100.0)], AVAILABLE_MM, DEMO) == []
    [alert] = soil_water_low([timeline_day(0, 50.0)], AVAILABLE_MM, DEMO)
    assert alert["severity"] == AlertSeverity.warning


def test_soil_water_low_ignores_days_outside_the_window() -> None:
    days = [timeline_day(-1, 10.0), timeline_day(14, 10.0)]

    assert soil_water_low(days, AVAILABLE_MM, DEMO) == []


def test_soil_water_low_needs_a_positive_capacity() -> None:
    with pytest.raises(ValueError):
        soil_water_low([timeline_day(0, 10.0)], 0.0, DEMO)


def test_five_wet_days_give_one_waterlogging_alert() -> None:
    days = [wet_day(i, 0.43 + i / 1000) for i in range(5)]

    alerts = waterlogging(days, LAYERS, DEMO)

    assert alerts == [
        {
            "type": "waterlogging",
            "severity": AlertSeverity.critical,
            "start_date": day_on(0),
            "end_date": day_on(4),
            "value": 0.434,
        }
    ]


def test_two_wet_days_are_not_waterlogging() -> None:
    days = [wet_day(0, 0.44), wet_day(1, 0.44), wet_day(2, 0.35)]

    assert waterlogging(days, LAYERS, DEMO) == []


def test_a_dry_day_splits_two_wet_periods() -> None:
    days = [wet_day(i, 0.44) for i in (0, 1, 2, 4, 5, 6)] + [wet_day(3, 0.35)]

    alerts = waterlogging(days, LAYERS, DEMO)

    assert [(a["start_date"], a["end_date"]) for a in alerts] == [
        (day_on(0), day_on(2)),
        (day_on(4), day_on(6)),
    ]


def test_the_limit_itself_is_not_wet() -> None:
    days = [wet_day(i, 0.42) for i in range(3)]

    assert waterlogging(days, LAYERS, DEMO) == []


def test_waterlogging_ignores_a_wet_week_in_the_past() -> None:
    days = [wet_day(i, 0.44) for i in range(-10, -3)]

    assert waterlogging(days, LAYERS, DEMO) == []


def test_the_fourth_layer_is_not_checked() -> None:
    days = [SoilWaterDay(date=day_on(i), sw=[0.30, 0.30, 0.30, 0.50]) for i in range(3)]

    assert waterlogging(days, LAYERS + [LayerLimits(dul=0.30, sat=0.45)], DEMO) == []
