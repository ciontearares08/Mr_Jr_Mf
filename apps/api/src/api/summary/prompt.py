"""The input and the instructions for an LLM health summary.

user_message() gives the LLM the fact sentences of api.summary.facts, and
SYSTEM_PROMPT tells it to join them into a short text.

summary_facts() keeps only what a farmer needs from the overview, in farmer
words: no geometry, no image links, no Zadoks codes and no raw model values.
The checks in api.summary.checks use it to find numbers and dates that the
text must not invent.
"""

import datetime as dt
from typing import Any

from api.results import stage_defs
from api.schemas.common import FloatRange
from api.schemas.overview import ConsistencyStatus, Metric, Overview
from api.summary.facts import key_points

MAX_WORDS = 70

# How many of the next stages the LLM sees
NEXT_STAGES = 2

# The prompt asks for fewer words than the checks allow, to leave a margin
PROMPT_WORDS = 65

SYSTEM_PROMPT = f"""\
You turn a list of facts about a wheat field into a short summary for the \
farmer.

Rules:
- Write 3 or 4 sentences, at most {PROMPT_WORDS} words. Join short facts into one sentence.
- End every sentence with a full stop. Do not use semicolons. Keep each \
sentence under 25 words.
- The first sentence gives the first fact, with its action. Keep the order \
of the facts.
- Keep every date, number, stage and action exactly as given. Keep every \
"because", "so" and "when" as given, and do not add new ones.
- Give every fact. If the text gets too long, shorten the wording, not the \
facts.
- Use only the given facts. Do not add numbers, dates, advice or reasons \
that are not in the facts.
- Keep "decide whether", "expected" and "probably". Do not make advice or a \
forecast stronger than the facts.
- Write plain text. Do not copy labels and do not use lists or bold."""


CONSISTENCY_TEXT = {
    ConsistencyStatus.on_track: "the crop looks as expected",
    ConsistencyStatus.behind_model: "the crop looks behind what was expected",
    ConsistencyStatus.not_enough_data: "not enough clear images to compare",
}


def day(value: dt.date | None) -> str | None:
    """5 June 2025, the way the farmer reads a date."""
    return f"{value.day} {value:%B %Y}" if value else None


def value_range(value: FloatRange | None, scale: float, digits: int) -> dict | None:
    if value is None:
        return None
    return {
        "low": round(value.min * scale, digits),
        "most_likely": round(value.median * scale, digits),
        "high": round(value.max * scale, digits),
    }


def metric(m: Metric, unit: str | None, scale: float = 1, digits: int = 0) -> dict:
    """A metric with its rating. unit None leaves the value out."""
    out: dict[str, Any] = {"rating": m.rating.value if m.rating else None}
    if unit is not None:
        out["value"] = value_range(m.value, scale, digits)
        out["unit"] = unit
    return out


def ndvi_label(overview: Overview, ndvi: float | None) -> str | None:
    """The legend label of an NDVI value, e.g. Moderate."""
    if ndvi is None or overview.satellite is None:
        return None
    legend = overview.satellite.legend
    for i, entry in enumerate(legend):
        if entry.min <= ndvi < entry.max or (
            i == len(legend) - 1 and ndvi == entry.max
        ):
            return entry.label
    return None


def summary_facts(overview: Overview) -> dict[str, Any]:
    """The facts the LLM may use, as a JSON-ready dict."""
    notes = {s.code: s.note for s in stage_defs()}
    stage = overview.stage
    sowing = overview.field.sowing
    metrics = overview.metrics

    sources = {
        "growth stage": stage,
        "leaf cover": metrics.lai,
        "soil water": metrics.paw,
        "predicted yield": metrics.predicted_yield,
        "weather": overview.weather,
        "alerts": overview.alerts,
        "satellite": overview.satellite,
    }

    weather = overview.weather
    satellite = overview.satellite
    return {
        "today": day(overview.as_of),
        "field": {
            "name": overview.field.name,
            "crop": overview.field.crop,
            "area_ha": round(overview.field.area_ha, 1),
        },
        "sowing": {
            "status": sowing.status.value,
            "date": day(sowing.date),
            "window_start": day(sowing.window_start),
            "window_end": day(sowing.window_end),
        },
        "current_stage": {
            "name": stage.current.name,
            "since": day(stage.current_since),
            "about": notes.get(stage.current.code),
        },
        "next_stages": [
            {
                "name": s.name,
                "earliest": day(s.date.min),
                "most_likely": day(s.date.median),
                "latest": day(s.date.max),
                "about": notes.get(s.code),
            }
            for s in stage.upcoming[:NEXT_STAGES]
        ],
        "crop_status": {
            # The LAI number means nothing to a farmer, so only its rating
            "leaf_cover": metric(metrics.lai, unit=None),
            "soil_water": metric(metrics.paw, unit="mm"),
            "predicted_yield": metric(
                metrics.predicted_yield, unit="t/ha", scale=0.001, digits=1
            ),
        },
        "weather_today": None
        if weather is None
        else {
            "condition": weather.condition.value if weather.condition else None,
            "temp_min_c": round(weather.temp_min_c),
            "temp_max_c": round(weather.temp_max_c),
            "rain_mm": round(weather.rain_mm, 1),
            "wind_ms": None if weather.wind_ms is None else round(weather.wind_ms),
        },
        "alerts": [
            {
                "severity": a.severity.value,
                "title": a.title,
                "reason": a.reason,
                "action": a.action,
            }
            for a in overview.alerts.items
        ],
        "satellite": None
        if satellite is None
        else {
            "image_date": day(satellite.observed_on),
            "greenness": ndvi_label(overview, satellite.mean_ndvi),
            "compared_with_forecast": CONSISTENCY_TEXT[satellite.consistency],
            "weakest_part_greenness": ndvi_label(
                overview,
                satellite.weakest_area.mean_ndvi if satellite.weakest_area else None,
            ),
        },
        "out_of_date": [
            {"data": name, "last_updated": day(source.updated_at.date())}
            for name, source in sources.items()
            if source and source.stale
        ],
    }


def user_message(overview: Overview) -> str:
    lines = "\n".join(f"- {point}" for point in key_points(overview))
    return f"Facts:\n{lines}\nSummary:"
