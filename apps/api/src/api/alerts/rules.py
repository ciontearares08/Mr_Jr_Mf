from __future__ import annotations

import datetime
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypedDict


class AlertDict(TypedDict):
    type: str
    severity: str
    start_date: datetime.date
    end_date: datetime.date
    value: float


@dataclass(frozen=True)
class LayerLimits:
    dul: float
    sat: float
    ll15: float | None = None


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _to_date(val: Any) -> datetime.date:
    if isinstance(val, datetime.date) and not isinstance(val, datetime.datetime):
        return val
    if isinstance(val, datetime.datetime):
        return val.date()
    if isinstance(val, str):
        return datetime.date.fromisoformat(val[:10])
    raise ValueError(f"Unsupported date value: {val!r}")


def _to_float(val: Any) -> float:
    if isinstance(val, Mapping):
        if "median" in val and val["median"] is not None:
            return float(val["median"])
        if "value" in val and val["value"] is not None:
            return float(val["value"])
    median = getattr(val, "median", None)
    if median is not None:
        return float(median)
    return float(val)


def _root_zone_usable_water_pct(day: Any, limits: Any) -> float | None:
    """Return median root-zone usable water percentage (0-100) for a day, if available."""
    for key in (
        "root_zone_usable_water_pct",
        "usable_water_pct",
        "root_usable_water_pct",
        "paw_pct",
    ):
        raw = _get(day, key)
        if raw is not None:
            return _to_float(raw)

    # Fallback: compute from root-zone water / PAW and root-zone limits if provided
    rz_water = None
    for key in ("root_zone_water_mm", "root_zone_paw_mm", "paw"):
        raw = _get(day, key)
        if raw is not None:
            rz_water = _to_float(raw)
            break

    if rz_water is None:
        return None

    rz_limits = _get(limits, "root_zone") or _get(limits, "root") or limits
    min_val = (
        _get(rz_limits, "ll15")
        if _get(rz_limits, "ll15") is not None
        else _get(rz_limits, "min", 0.0)
    )
    max_val = (
        _get(rz_limits, "dul")
        if _get(rz_limits, "dul") is not None
        else _get(rz_limits, "max")
    )
    if max_val is None or float(max_val) <= float(min_val):
        return None

    pct = ((rz_water - float(min_val)) / (float(max_val) - float(min_val))) * 100.0
    return max(0.0, min(100.0, pct))


def _layer_limits(limits: Any, idx: int) -> LayerLimits | None:
    layers = _get(limits, "layers") or _get(limits, "soil_layers") or limits
    if isinstance(layers, Sequence) and not isinstance(layers, (str, bytes)):
        if idx >= len(layers):
            return None
        entry = layers[idx]
    elif isinstance(layers, Mapping) and idx in layers:
        entry = layers[idx]
    else:
        return None

    dul = _get(entry, "dul")
    sat = _get(entry, "sat")
    if dul is None or sat is None:
        return None
    ll15 = _get(entry, "ll15")
    return LayerLimits(
        dul=float(dul),
        sat=float(sat),
        ll15=float(ll15) if ll15 is not None else None,
    )


def _layer_water_value(day: Any, idx: int) -> float | None:
    layers = _get(day, "layers") or _get(day, "soil_layers") or _get(day, "sw_layers")
    if not isinstance(layers, Sequence) or isinstance(layers, (str, bytes)):
        return None
    if idx >= len(layers):
        return None

    entry = layers[idx]
    for key in ("sw_mm", "water_mm", "sw", "water", "value", "median"):
        val = _get(entry, key)
        if val is not None:
            return _to_float(val)
    if isinstance(entry, (int, float)):
        return float(entry)
    return None


def soil_water_low(
    days: Iterable[Any],
    limits: Any,
    demo_date: datetime.date | str,
) -> list[AlertDict]:
    """Alert when median root-zone usable water is < 50% on any of the next 14 days."""
    start = _to_date(demo_date)
    end_horizon = start + datetime.timedelta(days=14)

    alerts: list[AlertDict] = []
    for day in days:
        d = _to_date(_get(day, "date"))
        if d < start or d >= end_horizon:
            continue

        pct = _root_zone_usable_water_pct(day, limits)
        if pct is None or pct >= 50.0:
            continue

        severity = "high" if pct < 25.0 else "warning"
        alerts.append(
            {
                "type": "soil_water_low",
                "severity": severity,
                "start_date": d,
                "end_date": d,
                "value": round(pct, 4),
            }
        )

    return alerts


def waterlogging(
    days: Iterable[Any],
    limits: Any,
    demo_date: datetime.date | str,
) -> list[AlertDict]:
    """Alert when a top-3 soil layer exceeds DUL + 0.8 * (SAT - DUL) for 3 consecutive days."""
    _ = _to_date(demo_date)
    ordered_days = sorted(days, key=lambda item: _to_date(_get(item, "date")))

    thresholds: dict[int, float] = {}
    for idx in range(3):
        lim = _layer_limits(limits, idx)
        if lim is not None:
            thresholds[idx] = lim.dul + 0.8 * (lim.sat - lim.dul)

    if not thresholds:
        return []

    alerts: list[AlertDict] = []
    for idx, threshold in thresholds.items():
        streak: list[tuple[datetime.date, float]] = []

        for day in ordered_days:
            d = _to_date(_get(day, "date"))
            val = _layer_water_value(day, idx)

            if val is not None and val > threshold:
                if streak and (d - streak[-1][0]).days == 1:
                    streak.append((d, val))
                else:
                    streak = [(d, val)]

                if len(streak) >= 3:
                    worst_val = max(v for _, v in streak)
                    alerts.append(
                        {
                            "type": "waterlogging",
                            "severity": "high",
                            "start_date": streak[0][0],
                            "end_date": streak[-1][0],
                            "value": round(worst_val, 4),
                        }
                    )
            else:
                streak = []

    return alerts
