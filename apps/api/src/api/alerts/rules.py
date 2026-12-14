"""Alert rules for soil water (S5-38): soil water low and waterlogging.

Each rule looks at the demo date and the next 13 days, and returns at most one
alert per dry or wet period, so the overview shows one card per problem.
S6-31 stores what the rules return.
"""

from __future__ import annotations

import datetime
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TypedDict

from api.schemas.overview import AlertSeverity
from api.schemas.timeline import TimelineDay

# The demo date and the 13 days after it
WINDOW_DAYS = 14

# Below this share of the root zone's available water, the crop starts to
# stress (the plan's limit). Below the critical limit it is severe.
SOIL_WATER_LOW_PCT = 50.0
SOIL_WATER_CRITICAL_PCT = 25.0

# A layer is wet above DUL + 0.8 * (SAT - DUL): 80 % of the way from field
# capacity to saturation, where air in the soil runs out for the roots
WATERLOGGING_FRACTION = 0.8
# Only the top 3 layers, where most roots of young wheat are
WATERLOGGING_LAYERS = 3
WATERLOGGING_MIN_DAYS = 3


class AlertDict(TypedDict):
    type: str
    severity: AlertSeverity
    start_date: datetime.date
    end_date: datetime.date
    value: float


@dataclass(frozen=True)
class LayerLimits:
    """The volumetric water limits (mm/mm) of one soil layer."""

    dul: float
    sat: float


@dataclass(frozen=True)
class SoilWaterDay:
    """The volumetric water of each layer on one day, top layer first.

    The same shape as `simulation_daily.sw`. S6-31 builds it from the median
    of the runs.
    """

    date: datetime.date
    sw: Sequence[float]


def _in_window(day: datetime.date, demo_date: datetime.date) -> bool:
    return demo_date <= day < demo_date + datetime.timedelta(days=WINDOW_DAYS)


def soil_water_low(
    days: Iterable[TimelineDay],
    available_water_mm: float,
    demo_date: datetime.date,
) -> list[AlertDict]:
    """One alert when the root zone is below 50 % of its available water.

    `days` is the `daily` list of the timeline, where `paw` is the water above
    LL15 in the root zone in mm. `available_water_mm` is the most it can hold,
    the sum of (DUL - LL15) * thickness over the root zone. The alert runs
    from the first to the last dry day, its value is the lowest percentage,
    and it is critical when any day is below 25 %.
    """
    if available_water_mm <= 0:
        raise ValueError(f"available_water_mm must be positive: {available_water_mm}")

    dry: list[tuple[datetime.date, float]] = []
    for day in days:
        if not _in_window(day.date, demo_date):
            continue
        pct = day.paw.median / available_water_mm * 100.0
        if pct < SOIL_WATER_LOW_PCT:
            dry.append((day.date, pct))

    if not dry:
        return []
    lowest = min(pct for _, pct in dry)
    return [
        {
            "type": "soil_water_low",
            "severity": AlertSeverity.critical
            if lowest < SOIL_WATER_CRITICAL_PCT
            else AlertSeverity.warning,
            "start_date": min(d for d, _ in dry),
            "end_date": max(d for d, _ in dry),
            "value": round(lowest, 1),
        }
    ]


def waterlogging(
    days: Iterable[SoilWaterDay],
    layers: Sequence[LayerLimits],
    demo_date: datetime.date,
) -> list[AlertDict]:
    """One alert per wet period of 3 days or more in the top 3 layers.

    A day is wet when any of the top 3 layers is above its limit. The alert
    runs from the first to the last wet day of the period, and its value is
    the highest volumetric water of a wet layer.
    """
    limits = [
        limit.dul + WATERLOGGING_FRACTION * (limit.sat - limit.dul)
        for limit in layers[:WATERLOGGING_LAYERS]
    ]

    alerts: list[AlertDict] = []
    streak: list[tuple[datetime.date, float]] = []

    def close_streak() -> None:
        if len(streak) >= WATERLOGGING_MIN_DAYS:
            alerts.append(
                {
                    "type": "waterlogging",
                    "severity": AlertSeverity.critical,
                    "start_date": streak[0][0],
                    "end_date": streak[-1][0],
                    "value": round(max(sw for _, sw in streak), 3),
                }
            )
        streak.clear()

    for day in sorted(days, key=lambda d: d.date):
        if not _in_window(day.date, demo_date):
            continue
        wet = [sw for sw, limit in zip(day.sw, limits, strict=False) if sw > limit]
        if not wet:
            close_streak()
            continue
        if streak and (day.date - streak[-1][0]).days != 1:
            close_streak()
        streak.append((day.date, max(wet)))
    close_streak()

    return alerts
