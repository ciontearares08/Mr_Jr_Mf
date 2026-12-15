"""The benchmark cases: one overview each, and what a good summary says.

Each case starts from the stub overview (api.routers.stubs) and changes the
parts it tests. Overview.model_validate() checks every case against the real
schema, so a schema change breaks the cases loudly.

must: patterns a good summary matches, one per fact it has to give.
must_not: patterns that show a wrong or made-up fact.
A pattern with first=True must match the first sentence.
"""

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from api.alerts.texts import alert_parts
from api.results import stage_defs
from api.routers.stubs import stub_overview
from api.schemas.overview import AlertSeverity, Overview


@dataclass(frozen=True)
class Pattern:
    label: str
    regex: str
    first: bool = False


@dataclass(frozen=True)
class Case:
    name: str
    about: str
    overview: Overview
    must: list[Pattern] = field(default_factory=list)
    must_not: list[Pattern] = field(default_factory=list)


NO_ALERTS = r"no (open )?alerts|nothing (needs|to do|requires)|no action|no (problems|issues|concerns)|no need to act"
HAS_NO_ALERTS = Pattern("does not say there are no alerts", NO_ALERTS)
IRRIGATION = Pattern("does not advise irrigation", r"irrigat")
DRAINAGE = Pattern("does not mention waterlogging", r"waterlog|drain")
FUNGICIDE = Pattern("does not advise fungicide", r"fungicid|spray")


def d(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def stage(code: str) -> dict[str, Any]:
    s = next(s for s in stage_defs() if s.code == code)
    return {"code": s.code, "name": s.name, "zadoks": s.zadoks}


def upcoming(code: str, first: str, likely: str, last: str) -> dict[str, Any]:
    return {**stage(code), "date": {"min": first, "median": likely, "max": last}}


def alert(
    number: int,
    rule: str,
    severity: AlertSeverity,
    start: str,
    end: str,
    as_of: str,
    stage_code: str | None = None,
) -> dict[str, Any]:
    rule_result: dict[str, Any] = {
        "type": rule,
        "severity": severity,
        "start_date": d(start),
        "end_date": d(end),
        "value": 0,
    }
    if stage_code:
        rule_result["stage"] = stage_code
    title, reason, action = alert_parts(rule_result)  # type: ignore[arg-type]
    return {
        "id": number,
        "rule": rule,
        "severity": severity.value,
        "title": title,
        "reason": reason,
        "action": action,
        "uncertainty": "Based on 10 simulated weather seasons. The real weather can move the dates.",
        "opened_on": as_of,
    }


def base(as_of: str) -> dict[str, Any]:
    """The stub overview with realistic values, moved to as_of."""
    o = stub_overview().model_dump(mode="json")
    updated = f"{as_of}T06:00:00Z"
    o["as_of"] = as_of
    o["summary"] = None
    o["field"]["sowing"] = {
        "status": "sown",
        "date": "2024-09-25",
        "window_start": None,
        "window_end": None,
    }
    for part in ("stage", "alerts", "weather", "satellite"):
        if o[part] is not None:
            o[part]["updated_at"] = updated
    for name, value, unit, rating in (
        ("lai", (3.0, 3.2, 3.5), "m²/m²", "good"),
        ("paw", (96, 104, 110), "mm", "good"),
        ("predicted_yield", (7200, 8100, 8900), "kg/ha", "good"),
    ):
        o["metrics"][name].update(
            updated_at=updated,
            value=dict(zip(("min", "median", "max"), value, strict=True)),
            unit=unit,
            rating=rating,
        )
    o["weather"]["date"] = as_of
    o["alerts"]["items"] = []
    return o


def build(o: dict[str, Any]) -> Overview:
    return Overview.model_validate(o)


def flag_leaf_soon() -> Case:
    o = base("2025-06-15")
    o["stage"]["current"] = stage("StemExtension")
    o["stage"]["current_since"] = "2025-05-28"
    o["stage"]["upcoming"] = [
        upcoming("FlagLeafAppearance", "2025-06-23", "2025-06-24", "2025-06-25"),
        upcoming("HeadEmergence", "2025-06-26", "2025-06-28", "2025-07-01"),
        upcoming("Anthesis", "2025-06-30", "2025-07-02", "2025-07-05"),
    ]
    o["alerts"]["items"] = [
        alert(
            1,
            "sensitive_stage",
            AlertSeverity.warning,
            "2025-06-23",
            "2025-06-25",
            "2025-06-15",
            "FlagLeafAppearance",
        )
    ]
    o["satellite"]["observed_on"] = "2025-06-12"
    return Case(
        name="flag_leaf_soon",
        about="One warning: a sensitive stage in about a week. All else is fine.",
        overview=build(o),
        must=[
            Pattern("gives the current stage", r"stem extension"),
            Pattern("names the next stage", r"flag leaf"),
            Pattern(
                "gives the flag leaf dates",
                r"2[345](th)? june|june 2[345]|(next|about a|within a) week|8 days|10 days",
            ),
            Pattern(
                "leads with the alert",
                r"flag leaf|drought|waterlog|sensitive",
                first=True,
            ),
        ],
        must_not=[HAS_NO_ALERTS, IRRIGATION],
    )


def drought_critical() -> Case:
    o = base("2025-06-20")
    o["stage"]["current"] = stage("HeadEmergence")
    o["stage"]["current_since"] = "2025-06-18"
    o["stage"]["upcoming"] = [
        upcoming("Anthesis", "2025-06-27", "2025-06-30", "2025-07-03"),
        upcoming("MilkDevelopment", "2025-07-10", "2025-07-14", "2025-07-19"),
    ]
    o["metrics"]["paw"].update(
        value={"min": 14, "median": 22, "max": 31}, rating="worst"
    )
    o["metrics"]["predicted_yield"].update(
        value={"min": 5600, "median": 6900, "max": 7800}, rating="fair"
    )
    o["weather"].update(
        condition="clear",
        temp_c=24.1,
        temp_min_c=14.2,
        temp_max_c=28.6,
        rain_mm=0,
        humidity_pct=48,
    )
    o["alerts"]["items"] = [
        alert(
            1,
            "soil_water_low",
            AlertSeverity.critical,
            "2025-06-22",
            "2025-06-30",
            "2025-06-20",
        ),
        alert(
            2,
            "sensitive_stage",
            AlertSeverity.warning,
            "2025-06-27",
            "2025-07-03",
            "2025-06-20",
            "Anthesis",
        ),
    ]
    o["satellite"]["observed_on"] = "2025-06-18"
    return Case(
        name="drought_critical",
        about="A critical dry-soil alert and a warning for flowering. The critical one must come first.",
        overview=build(o),
        must=[
            Pattern(
                "leads with the dry soil", r"dry|soil water|drought|water", first=True
            ),
            Pattern("gives the irrigation action", r"irrigat"),
            Pattern("names the next stage", r"flowering"),
            Pattern("gives the current stage", r"heading"),
        ],
        must_not=[HAS_NO_ALERTS, Pattern("does not mention waterlogging", r"waterlog")],
    )


def waterlogging() -> Case:
    o = base("2025-03-20")
    o["stage"]["current"] = stage("Tillering")
    o["stage"]["current_since"] = "2025-03-02"
    o["stage"]["upcoming"] = [
        upcoming("StemExtension", "2025-04-08", "2025-04-12", "2025-04-18"),
        upcoming("FlagLeafAppearance", "2025-05-10", "2025-05-16", "2025-05-22"),
    ]
    o["metrics"]["lai"].update(
        value={"min": 0.8, "median": 0.9, "max": 1.0}, rating="fair"
    )
    o["metrics"]["paw"].update(
        value={"min": 150, "median": 158, "max": 163}, rating="fair"
    )
    o["weather"].update(
        condition="rain",
        temp_c=6.3,
        temp_min_c=3.1,
        temp_max_c=8.4,
        rain_mm=27.5,
        humidity_pct=96,
    )
    o["alerts"]["items"] = [
        alert(
            1,
            "waterlogging",
            AlertSeverity.warning,
            "2025-03-21",
            "2025-03-24",
            "2025-03-20",
        ),
    ]
    o["satellite"] = None
    return Case(
        name="waterlogging",
        about="Heavy rain today and a waterlogging warning in early spring.",
        overview=build(o),
        must=[
            Pattern(
                "leads with the wet soil",
                r"waterlog|wet|standing water|flood",
                first=True,
            ),
            Pattern("gives the drainage action", r"drain"),
            Pattern("gives the current stage", r"tillering"),
            Pattern("names the next stage", r"stem extension"),
        ],
        must_not=[
            HAS_NO_ALERTS,
            IRRIGATION,
            Pattern("does not say dry", r"\bdry|drought"),
        ],
    )


def quiet_autumn() -> Case:
    o = base("2024-11-10")
    o["stage"]["current"] = stage("Emergence")
    o["stage"]["current_since"] = "2024-10-08"
    o["stage"]["upcoming"] = [
        upcoming("Tillering", "2025-03-10", "2025-03-19", "2025-03-30"),
        upcoming("StemExtension", "2025-04-08", "2025-04-14", "2025-04-22"),
    ]
    o["metrics"]["lai"].update(value={"min": 0.3, "median": 0.3, "max": 0.3})
    o["weather"].update(
        condition="cloudy", temp_c=7.2, temp_min_c=4.0, temp_max_c=9.1, rain_mm=0.4
    )
    o["satellite"] = None
    return Case(
        name="quiet_autumn",
        about="No alerts in autumn. The summary must not invent a problem.",
        overview=build(o),
        must=[
            Pattern("gives the current stage", r"emergen|emerged"),
            Pattern("names the next stage", r"tillering"),
            Pattern("says nothing needs action", NO_ALERTS),
        ],
        must_not=[
            IRRIGATION,
            DRAINAGE,
            FUNGICIDE,
            Pattern("does not warn", r"warning|risk|critical"),
        ],
    )


def planned_sowing() -> Case:
    o = base("2025-09-10")
    o["field"]["sowing"] = {
        "status": "planned",
        "date": None,
        "window_start": "2025-09-20",
        "window_end": "2025-10-05",
    }
    o["stage"]["current"] = stage("Sowing")
    o["stage"]["current_since"] = "2025-09-10"
    o["stage"]["upcoming"] = [
        upcoming("Germination", "2025-09-24", "2025-09-29", "2025-10-08"),
        upcoming("Emergence", "2025-10-02", "2025-10-09", "2025-10-20"),
    ]
    o["metrics"]["lai"].update(value=None, rating=None)
    o["metrics"]["predicted_yield"].update(
        value={"min": 6400, "median": 8000, "max": 9300}, rating=None
    )
    o["satellite"] = None
    return Case(
        name="planned_sowing",
        about="The field is not sown yet. Sowing is planned in a window.",
        overview=build(o),
        must=[
            Pattern(
                "says sowing is planned",
                r"not (yet )?(been )?sown|planned|plan to sow|will be sown|sowing window|yet to be sown",
            ),
            Pattern(
                "gives the sowing window",
                r"20 september|september 20|5 october|october 5",
            ),
        ],
        must_not=[
            Pattern(
                "does not say it is sown",
                r"(was|is|has been) sown(?! yet)|after sowing on",
            ),
            IRRIGATION,
            DRAINAGE,
        ],
    )


def stale_data() -> Case:
    o = base("2025-06-15")
    o["stage"]["current"] = stage("StemExtension")
    o["stage"]["current_since"] = "2025-05-28"
    o["stage"]["upcoming"] = [
        upcoming("FlagLeafAppearance", "2025-06-22", "2025-06-24", "2025-06-27"),
        upcoming("HeadEmergence", "2025-06-26", "2025-06-29", "2025-07-03"),
    ]
    for part in (o["stage"], o["alerts"], o["satellite"], *o["metrics"].values()):
        part["stale"] = True
        part["updated_at"] = "2025-06-02T06:00:00Z"
    o["weather"] = None
    return Case(
        name="stale_data",
        about="Every source is out of date and there is no weather for today.",
        overview=build(o),
        must=[
            Pattern(
                "says the data is old",
                r"out of date|outdated|old|not (been )?updated|not current|stale|not up to date|may have changed",
            ),
            Pattern("gives the current stage", r"stem extension"),
        ],
        must_not=[
            Pattern(
                "does not invent weather",
                r"°|degrees|\d+ ?c\b|\d+ ?mm|sunny|rain(y|ing)?\b",
            ),
        ],
    )


def satellite_behind() -> Case:
    o = base("2025-05-20")
    o["stage"]["current"] = stage("StemExtension")
    o["stage"]["current_since"] = "2025-05-02"
    o["stage"]["upcoming"] = [
        upcoming("FlagLeafAppearance", "2025-05-29", "2025-06-01", "2025-06-04"),
        upcoming("HeadEmergence", "2025-06-06", "2025-06-09", "2025-06-13"),
    ]
    o["satellite"].update(
        observed_on="2025-05-17",
        mean_ndvi=0.48,
        consistency="behind_model",
    )
    o["satellite"]["weakest_area"]["mean_ndvi"] = 0.29
    return Case(
        name="satellite_behind",
        about="No alerts, but the satellite image shows the crop behind and a weak patch.",
        overview=build(o),
        must=[
            Pattern("mentions the satellite", r"satellite|image|from space|picture"),
            Pattern(
                "says the crop is behind",
                r"behind|slower|less (green|growth)|weaker|lagg?ing|later than",
            ),
            Pattern(
                "mentions the weak part",
                r"part of the field|patch|area|spot|corner|weak",
            ),
        ],
        must_not=[Pattern("does not give NDVI values", r"0\.\d")],
    )


def no_yield() -> Case:
    o = base("2025-06-15")
    o["stage"]["current"] = stage("StemExtension")
    o["stage"]["current_since"] = "2025-05-28"
    o["stage"]["upcoming"] = [
        upcoming("FlagLeafAppearance", "2025-06-23", "2025-06-24", "2025-06-25"),
        upcoming("HeadEmergence", "2025-06-26", "2025-06-28", "2025-07-01"),
    ]
    o["metrics"]["predicted_yield"].update(value=None, rating=None)
    o["metrics"]["lai"].update(value=None, rating=None)
    o["alerts"]["items"] = [
        alert(
            1,
            "sensitive_stage",
            AlertSeverity.warning,
            "2025-06-23",
            "2025-06-25",
            "2025-06-15",
            "FlagLeafAppearance",
        )
    ]
    return Case(
        name="no_yield",
        about="There is no yield forecast. The summary must not invent one.",
        overview=build(o),
        must=[Pattern("names the next stage", r"flag leaf")],
        must_not=[
            Pattern(
                "does not invent a yield",
                r"\d+(\.\d+)? ?(t|tonnes?|tons?|kg|hkg)\b|t/ha",
            ),
            HAS_NO_ALERTS,
        ],
    )


def near_harvest() -> Case:
    o = base("2025-08-05")
    o["stage"]["current"] = stage("DoughDevelopment")
    o["stage"]["current_since"] = "2025-07-28"
    o["stage"]["upcoming"] = [
        upcoming("HarvestRipe", "2025-08-12", "2025-08-16", "2025-08-22"),
    ]
    o["metrics"]["predicted_yield"].update(
        value={"min": 7900, "median": 8300, "max": 8600}
    )
    o["metrics"]["lai"].update(
        value={"min": 1.1, "median": 1.2, "max": 1.3}, rating="fair"
    )
    o["weather"].update(
        condition="clear", temp_c=21.0, temp_min_c=13.5, temp_max_c=24.8, rain_mm=0
    )
    o["satellite"]["observed_on"] = "2025-08-02"
    return Case(
        name="near_harvest",
        about="No alerts, harvest in one to three weeks, good yield.",
        overview=build(o),
        must=[
            Pattern("mentions harvest", r"harvest"),
            Pattern(
                "gives the harvest dates",
                r"1[2-9](th)? august|2[0-2](th)? august|august 1[2-9]|august 2[0-2]|mid-august|(one|two|three|1|2|3) weeks|\d+ days",
            ),
            Pattern("gives the yield", r"8\.3|8,300|8300|yield"),
            Pattern("says nothing needs action", NO_ALERTS),
        ],
        must_not=[IRRIGATION, DRAINAGE, FUNGICIDE],
    )


def all_cases() -> list[Case]:
    return [
        flag_leaf_soon(),
        drought_critical(),
        waterlogging(),
        quiet_autumn(),
        planned_sowing(),
        stale_data(),
        satellite_behind(),
        no_yield(),
        near_harvest(),
    ]
