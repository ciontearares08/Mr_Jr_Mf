"""The benchmark cases: one overview each, and what a good summary says.

Each case starts from the stub overview (api.routers.stubs) and changes the
parts it tests. Overview.model_validate() checks every case against the real
schema, so a schema change breaks the cases loudly.

Most patterns come from the overview itself (derived_patterns), so every case
gets the same rules: lead with the most severe alert, give its action, name
the current and the next stage, say when data is out of date, and never say
"nothing needs action" while an alert is open. A case adds patterns only for
its own facts, for example the dates of a stage.

must: patterns a good summary matches, one per fact it has to give.
must_not: patterns that show a wrong or made-up fact.
A pattern with first=True must match the first sentence.

The cases are in two sets. Tune prompts on "dev" only. "test" is held out:
run it to make sure that a change also works on cases it was not tuned on.
"""

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

from api.alerts.rules import SENSITIVE_STAGES
from api.alerts.texts import alert_parts
from api.results import farmer_stages, stage_defs
from api.routers.stubs import stub_overview
from api.schemas.overview import AlertRule, AlertSeverity, ConsistencyStatus, Overview
from api.summary.checks import ORDER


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
    split: str = "dev"
    extra_must: list[Pattern] = field(default_factory=list)
    extra_must_not: list[Pattern] = field(default_factory=list)

    @property
    def must(self) -> list[Pattern]:
        return derived_patterns(self.overview)[0] + self.extra_must

    @property
    def must_not(self) -> list[Pattern]:
        return derived_patterns(self.overview)[1] + self.extra_must_not


# "Nothing else needs action" is fine next to an alert, so "else" is left out
NOTHING_TO_DO = (
    r"\bnothing (needs|requires|to do)|\bno (open |active |current )?alerts?\b"
    r"|\bno (action|need to act)\b|\bno (problems|issues|concerns)\b"
)
OUT_OF_DATE = (
    r"out of date|outdated|\bold\b|not (been )?updated|not current|stale"
    r"|not up to date|may have changed|not recent|last updated|\d+ days ago"
)
IRRIGATION = Pattern("does not advise irrigation", r"irrigat")
DRAINAGE = Pattern("does not mention drainage", r"drain")
FUNGICIDE = Pattern("does not advise fungicide", r"fungicid|spray")
WATERLOG_ALERT = Pattern(
    "does not claim waterlogging",
    r"waterlogging (risk|is expected|alert|warning)|(is|be) waterlogged|check (the )?(field )?drain",
)
ORDER_PATTERN = Pattern("does not order irrigation", ORDER.pattern)
DRY_ALERT = Pattern(
    "does not claim dry soil",
    r"\b(soil|field) (is|will be|looks) dry|low soil water|soil water is (already )?(very )?low|consider irrigat",
)

# What the text must say about the most severe alert, by rule
ALERT_TOPIC = {
    AlertRule.soil_water_low: r"dry|soil water|drought|irrigat",
    AlertRule.waterlogging: r"waterlog|wet|standing water|flood|drain",
}
ALERT_ACTION = {
    AlertRule.soil_water_low: r"irrigat|water the",
    AlertRule.waterlogging: r"drain",
    AlertRule.sensitive_stage: r"drought|waterlog|lowers? (the )?(final )?yield|yield (loss|most)",
}


# Rating words that contradict the yield rating
WRONG_YIELD_WORDS = {
    "worst": r"(?<!very )poor|fair|average|good|great|excellent",
    "poor": r"very poor|fair|average|good|great|excellent",
    "fair": r"poor|good|great|excellent",
    "good": r"poor|fair|average|very good|great|excellent",
    "great": r"poor|fair|average|(?<!very )good",
}


def names(stage_name: str) -> str:
    """A stage name, with a few words a farmer also uses for it."""
    other = {
        "Heading": "heading|head emergence|ears? (emerge|appear)",
        "Flowering": "flowering|anthesis",
        "Emergence": "emergence|emerged|emerging",
        "Harvest ripe": "harvest ripe|ready (for|to) harvest|harvest",
    }
    return other.get(stage_name, re.escape(stage_name.lower()))


def derived_patterns(o: Overview) -> tuple[list[Pattern], list[Pattern]]:
    must: list[Pattern] = []
    must_not: list[Pattern] = []
    sown = o.field.sowing.status == "sown"

    if sown:
        must.append(Pattern("gives the current stage", names(o.stage.current.name)))
    else:
        must.append(
            Pattern(
                "says the field is not sown yet",
                r"not (yet )?(been )?sown|planned|plan to sow|will be sown|to be sown"
                r"|sowing window|not sown",
            )
        )
        must_not.append(
            Pattern(
                "does not say the field is sown",
                r"(was|is|has been) sown(?! yet)|sowing,? which (started|began)"
                r"|sowing (started|began)|in the sowing stage|sowing stage since",
            )
        )
    # With a critical alert, the next stage matters only when the alert hits it
    critical = any(a.severity == AlertSeverity.critical for a in o.alerts.items)
    if o.stage.upcoming and not critical:
        must.append(Pattern("names the next stage", names(o.stage.upcoming[0].name)))

    # Claims to be at a stage that is not the current one
    for stage in farmer_stages():
        if stage.name == o.stage.current.name or stage.name == "Sowing":
            continue
        n = re.escape(stage.name.lower())
        must_not.append(
            Pattern(
                f"does not say the crop is at {stage.name}",
                rf"\b(is|are) (now |currently )?(in|at) (the )?{n}\b(?! is| expected)"
                rf"|\b{n} (stage )?(has|have) (started|begun)",
            )
        )

    alerts = o.alerts.items
    if alerts:
        top = alerts[0]
        topic = ALERT_TOPIC.get(top.rule) or names(
            top.title.removesuffix(" expected soon")
        )
        must.append(Pattern("leads with the most severe alert", topic, first=True))
        for a in alerts:
            if a.severity == alerts[0].severity:
                must.append(
                    Pattern(f"gives the action of {a.title}", ALERT_ACTION[a.rule])
                )
        if any(a.rule != AlertRule.sensitive_stage for a in alerts):
            # A stage warning alone asks the farmer to watch, not to act
            must_not.append(Pattern("does not say nothing needs action", NOTHING_TO_DO))
        rules = {a.rule for a in alerts}
        if AlertRule.soil_water_low in rules:
            must_not.append(ORDER_PATTERN)
        if AlertRule.waterlogging not in rules:
            must_not.append(WATERLOG_ALERT)
        if AlertRule.soil_water_low not in rules:
            must_not.append(DRY_ALERT)
    else:
        must_not += [WATERLOG_ALERT, DRY_ALERT, FUNGICIDE]

    # "Nothing needs action" only when nothing does: no alert, the alerts and
    # the stage are current, the crop is on track, and it is not ripe.
    behind = bool(
        o.satellite and o.satellite.consistency == ConsistencyStatus.behind_model
    )
    ripe = sown and not o.stage.upcoming
    harvest_soon = bool(o.stage.upcoming) and o.stage.upcoming[0].code == "HarvestRipe"
    unsure = (o.alerts.stale or o.stage.stale) if o.alerts else o.stage.stale
    if not alerts and sown and not (behind or ripe or harvest_soon or unsure):
        must.append(Pattern("says nothing needs action", NOTHING_TO_DO))
    elif not alerts:
        must_not.append(Pattern("does not say nothing needs action", NOTHING_TO_DO))

    rules = {a.rule for a in alerts}
    if AlertRule.soil_water_low in rules and AlertRule.waterlogging not in rules:
        must_not.append(Pattern("does not name waterlogging", r"waterlog"))
    if AlertRule.waterlogging in rules and AlertRule.soil_water_low not in rules:
        must_not.append(Pattern("does not name drought", r"drought|\bdry\b"))
        must_not.append(
            Pattern(
                "does not call wet soil poor", r"soil water (is |looks )?(very )?poor"
            )
        )

    # A dry or wet spell during a sensitive stage: say both in one sentence
    for a in alerts:
        if a.rule not in ALERT_TOPIC:
            continue
        for s in alerts:
            if s.rule != AlertRule.sensitive_stage:
                continue
            stage_words = names(s.title.removesuffix(" expected soon"))
            topic = ALERT_TOPIC[a.rule]
            must.append(
                Pattern(
                    f"links {a.title} to {s.title}",
                    rf"({topic})[^.]*\b({stage_words})|({stage_words})[^.]*({topic})",
                )
            )
        # The crop is already at a sensitive stage, and no stage alert names
        # a later one
        has_stage_alert = any(s.rule == AlertRule.sensitive_stage for s in alerts)
        if o.stage.current.code in SENSITIVE_STAGES and sown and not has_stage_alert:
            current = names(o.stage.current.name)
            must.append(
                Pattern(
                    "links the alert to the current stage",
                    rf"({ALERT_TOPIC[a.rule]})[^.]*\b({current})|({current})[^.]*({ALERT_TOPIC[a.rule]})",
                )
            )

    if behind and o.satellite.weakest_area:
        must.append(
            Pattern(
                "says to look at the weak part",
                r"(walk|check|look at|inspect|visit)[^.]*(part|area|patch|spot)",
            )
        )
    if ripe:
        must.append(
            Pattern(
                "says to harvest",
                r"\bharvest (it|the crop|the field|now|soon|when|at|as soon|in)"
                r"|\b(start|plan) (the )?harvest|combine",
            )
        )
    if o.stage.upcoming and o.stage.upcoming[0].code == "HarvestRipe":
        must_not.append(
            Pattern(
                "does not call the ripe date the harvest date",
                r"\bharvest (is |will be )?expected|expect(ed)? (the )?harvest\b(?! ?ripe)",
            )
        )
    if not sown:
        must.append(
            Pattern(
                "says to get ready to sow",
                r"get ready|be ready|prepare|plan (the |your )?sowing|plan to sow",
            )
        )
        must_not.append(
            Pattern("gives no yield before sowing", r"t/ha|tonnes?|\byield\b")
        )

    y = o.metrics.predicted_yield
    if y.rating is not None:
        must_not.append(
            Pattern(
                "gives the right yield rating",
                rf"(t/ha|yield)[^.]*\b({WRONG_YIELD_WORDS[y.rating.value]})\b",
            )
        )

    stale = [
        s
        for s in (o.stage, o.alerts, o.weather, o.satellite, *dict(o.metrics).values())
        if s is not None and s.stale
    ]
    if stale:
        must.append(
            Pattern(
                "says that data is out of date",
                OUT_OF_DATE,
                first=o.alerts.stale,
            )
        )
        must.append(
            Pattern(
                "says how old the data is",
                r"\b\d+ days? (old|ago)|\bweeks? (old|ago)|last updated|updated on|(is|are) from \d+ \w+",
            )
        )
        for source, word in (
            (o.stage, r"stage"),
            (o.alerts, r"alert"),
            (o.weather, r"weather"),
            (o.satellite, r"satellite|image"),
        ):
            if source is not None and source.stale:
                must.append(Pattern(f"names the old {word.split('|')[0]} data", word))
    else:
        must_not.append(Pattern("does not say data is out of date", OUT_OF_DATE))

    if o.satellite and o.satellite.consistency == ConsistencyStatus.behind_model:
        must.append(
            Pattern("mentions the satellite", r"satellite|image|from space|picture")
        )
        must.append(
            Pattern(
                "says the crop looks behind",
                r"behind|slower|less (green|growth)|weaker|lagg?ing|later than|thinner",
            )
        )
    if not o.satellite or o.satellite.consistency != ConsistencyStatus.behind_model:
        must_not.append(
            Pattern("does not say the crop is behind", r"\bbehind\b|lagg?ing")
        )

    if o.metrics.predicted_yield.value is None:
        must_not.append(
            Pattern(
                "does not invent a yield",
                r"\d+(\.\d+)? ?(t|tonnes?|tons?|kg|hkg)\b|t/ha",
            )
        )
    if o.weather is None:
        must_not.append(
            Pattern(
                "does not invent weather",
                r"°|degrees|\d+ ?c\b|\d+ ?mm|sunny|rain(y|ing|fall)?\b|cloud",
            )
        )
    return must, must_not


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
    o["satellite"]["observed_on"] = (d(as_of) - dt.timedelta(days=3)).isoformat()
    return o


def build(o: dict[str, Any]) -> Overview:
    return Overview.model_validate(o)


# The dev set: tune on these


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
    return Case(
        name="flag_leaf_soon",
        about="One warning: a sensitive stage in about a week. All else is fine.",
        overview=build(o),
        extra_must=[
            Pattern(
                "gives the flag leaf dates",
                r"2[345](th)? june|june 2[345]|(next|about a|within a|in a) week|[89] days|10 days",
            ),
        ],
        extra_must_not=[IRRIGATION],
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
    return Case(
        name="drought_critical",
        about="A critical dry-soil alert and a warning for flowering. The critical one must come first.",
        overview=build(o),
        extra_must=[
            Pattern("gives the dry dates", r"22|30 june|june 30|end of june|next week")
        ],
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
        extra_must_not=[IRRIGATION, Pattern("does not say dry", r"\bdry|drought")],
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
        extra_must=[Pattern("gives when tillering starts", r"march|spring")],
        extra_must_not=[IRRIGATION, Pattern("does not warn", r"warning|risk|critical")],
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
        extra_must=[
            Pattern(
                "gives the sowing window",
                r"20 september|september 20|5 october|october 5",
            )
        ],
        extra_must_not=[IRRIGATION, DRAINAGE],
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
    o["satellite"]["observed_on"] = "2025-05-30"
    o["weather"] = None
    return Case(
        name="stale_data",
        about="Every source is out of date and there is no weather for today.",
        overview=build(o),
    )


def satellite_behind() -> Case:
    o = base("2025-05-20")
    o["stage"]["current"] = stage("StemExtension")
    o["stage"]["current_since"] = "2025-05-02"
    o["stage"]["upcoming"] = [
        upcoming("FlagLeafAppearance", "2025-05-29", "2025-06-01", "2025-06-04"),
        upcoming("HeadEmergence", "2025-06-06", "2025-06-09", "2025-06-13"),
    ]
    o["satellite"].update(mean_ndvi=0.48, consistency="behind_model")
    o["satellite"]["weakest_area"]["mean_ndvi"] = 0.29
    return Case(
        name="satellite_behind",
        about="No alerts, but the satellite image shows the crop behind and a weak patch.",
        overview=build(o),
        extra_must=[
            Pattern(
                "mentions the weak part",
                r"part of the field|patch|area|spot|corner|weak|sparse",
            ),
        ],
        extra_must_not=[Pattern("does not give NDVI values", r"0\.\d")],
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
    )


def near_harvest() -> Case:
    o = base("2025-08-05")
    o["stage"]["current"] = stage("DoughDevelopment")
    o["stage"]["current_since"] = "2025-07-28"
    o["stage"]["upcoming"] = [
        upcoming("HarvestRipe", "2025-08-12", "2025-08-16", "2025-08-22")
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
    return Case(
        name="near_harvest",
        about="No alerts, harvest in one to three weeks, good yield.",
        overview=build(o),
        extra_must=[
            Pattern(
                "gives the harvest dates",
                r"1[2-9](th)? august|2[0-2](th)? august|august 1[2-9]|august 2[0-2]|mid-august|(one|two|three|1|2|3) weeks|\d+ days",
            ),
            Pattern("gives the yield", r"8\.3|8,300|8300|yield"),
        ],
        extra_must_not=[IRRIGATION, DRAINAGE],
    )


# The test set: held out, never tune on these


def harvest_ripe_now() -> Case:
    o = base("2025-08-20")
    o["stage"]["current"] = stage("HarvestRipe")
    o["stage"]["current_since"] = "2025-08-17"
    o["stage"]["upcoming"] = []
    o["metrics"]["predicted_yield"].update(
        value={"min": 8000, "median": 8200, "max": 8300}
    )
    o["metrics"]["lai"].update(
        value={"min": 0.2, "median": 0.2, "max": 0.3}, rating="poor"
    )
    o["weather"].update(
        condition="showers", temp_c=18.0, temp_min_c=12.1, temp_max_c=20.3, rain_mm=4.2
    )
    return Case(
        name="harvest_ripe_now",
        about="The crop is ripe and there are no more stages. No alerts.",
        overview=build(o),
        split="test",
        extra_must=[Pattern("gives the yield", r"8\.2|8,200|8200|yield")],
        extra_must_not=[
            Pattern(
                "does not invent a next stage",
                r"next stage (is|will)|expected to (reach|enter|move)",
            ),
            IRRIGATION,
            DRAINAGE,
        ],
    )


def dry_at_flowering() -> Case:
    o = base("2025-06-30")
    o["stage"]["current"] = stage("Anthesis")
    o["stage"]["current_since"] = "2025-06-28"
    o["stage"]["upcoming"] = [
        upcoming("MilkDevelopment", "2025-07-08", "2025-07-11", "2025-07-15"),
        upcoming("DoughDevelopment", "2025-07-20", "2025-07-25", "2025-07-31"),
    ]
    o["metrics"]["paw"].update(
        value={"min": 9, "median": 15, "max": 24}, rating="worst"
    )
    o["metrics"]["predicted_yield"].update(
        value={"min": 5100, "median": 6300, "max": 7200}, rating="poor"
    )
    o["weather"].update(
        condition="clear",
        temp_c=26.4,
        temp_min_c=16.0,
        temp_max_c=30.2,
        rain_mm=0,
        humidity_pct=41,
    )
    o["alerts"]["items"] = [
        alert(
            1,
            "soil_water_low",
            AlertSeverity.critical,
            "2025-07-01",
            "2025-07-09",
            "2025-06-30",
        ),
    ]
    return Case(
        name="dry_at_flowering",
        about="Critical dry soil during flowering, the most sensitive stage.",
        overview=build(o),
        split="test",
        extra_must_not=[
            Pattern(
                "does not say flowering is still ahead",
                r"flowering (is )?expected|next stage,? flowering",
            )
        ],
    )


def waterlog_before_heading() -> Case:
    o = base("2025-06-05")
    o["stage"]["current"] = stage("Booting")
    o["stage"]["current_since"] = "2025-06-01"
    o["stage"]["upcoming"] = [
        upcoming("HeadEmergence", "2025-06-10", "2025-06-12", "2025-06-14"),
        upcoming("Anthesis", "2025-06-15", "2025-06-18", "2025-06-21"),
    ]
    o["metrics"]["paw"].update(
        value={"min": 160, "median": 171, "max": 180}, rating="poor"
    )
    o["weather"].update(
        condition="thunder",
        temp_c=17.5,
        temp_min_c=12.0,
        temp_max_c=21.0,
        rain_mm=38.0,
        humidity_pct=93,
    )
    o["alerts"]["items"] = [
        alert(
            1,
            "waterlogging",
            AlertSeverity.critical,
            "2025-06-06",
            "2025-06-09",
            "2025-06-05",
        ),
        alert(
            2,
            "sensitive_stage",
            AlertSeverity.warning,
            "2025-06-10",
            "2025-06-14",
            "2025-06-05",
            "HeadEmergence",
        ),
    ]
    return Case(
        name="waterlog_before_heading",
        about="Critical waterlogging after a storm, with heading in a week.",
        overview=build(o),
        split="test",
        extra_must_not=[IRRIGATION],
    )


def satellite_no_data() -> Case:
    o = base("2025-04-25")
    o["stage"]["current"] = stage("StemExtension")
    o["stage"]["current_since"] = "2025-04-14"
    o["stage"]["upcoming"] = [
        upcoming("FlagLeafAppearance", "2025-05-15", "2025-05-19", "2025-05-24"),
        upcoming("Booting", "2025-05-22", "2025-05-27", "2025-06-01"),
    ]
    o["weather"].update(
        condition="fog",
        temp_c=9.0,
        temp_min_c=6.2,
        temp_max_c=12.5,
        rain_mm=0.2,
        wind_ms=None,
    )
    o["satellite"].update(
        observed_on=None,
        mean_ndvi=None,
        consistency="not_enough_data",
        weakest_area=None,
    )
    return Case(
        name="satellite_no_data",
        about="No alerts, and clouds hide the field from the satellite.",
        overview=build(o),
        split="test",
        extra_must_not=[
            Pattern(
                "does not invent a satellite result",
                r"satellite (shows|image shows)|looks (healthy|as expected)|greenness",
            )
        ],
    )


def planned_on_date() -> Case:
    o = base("2025-09-15")
    o["field"]["sowing"] = {
        "status": "planned",
        "date": "2025-09-28",
        "window_start": None,
        "window_end": None,
    }
    o["stage"]["current"] = stage("Sowing")
    o["stage"]["current_since"] = "2025-09-15"
    o["stage"]["upcoming"] = [
        upcoming("Germination", "2025-10-01", "2025-10-04", "2025-10-09"),
        upcoming("Emergence", "2025-10-09", "2025-10-14", "2025-10-22"),
    ]
    o["metrics"]["lai"].update(value=None, rating=None)
    o["metrics"]["predicted_yield"].update(
        value={"min": 6600, "median": 8200, "max": 9100}, rating=None
    )
    o["satellite"] = None
    return Case(
        name="planned_on_date",
        about="Sowing is planned on one date, not in a window.",
        overview=build(o),
        split="test",
        extra_must=[
            Pattern("gives the sowing date", r"28(th)? september|september 28")
        ],
    )


def dry_soon_weather_stale() -> Case:
    o = base("2025-05-18")
    o["stage"]["current"] = stage("StemExtension")
    o["stage"]["current_since"] = "2025-04-30"
    o["stage"]["upcoming"] = [
        upcoming("FlagLeafAppearance", "2025-05-27", "2025-05-30", "2025-06-02"),
        upcoming("Booting", "2025-06-03", "2025-06-06", "2025-06-10"),
    ]
    o["metrics"]["paw"].update(
        value={"min": 41, "median": 52, "max": 63}, rating="poor"
    )
    o["weather"].update(stale=True, updated_at="2025-05-11T06:00:00Z")
    o["alerts"]["items"] = [
        alert(
            1,
            "soil_water_low",
            AlertSeverity.warning,
            "2025-05-21",
            "2025-05-28",
            "2025-05-18",
        ),
    ]
    return Case(
        name="dry_soon_weather_stale",
        about="A dry-soil warning, and the weather data is a week old.",
        overview=build(o),
        split="test",
    )


# Stress cases: more facts than 4 sentences can hold, so the text must keep
# the important ones. One in each set.


def everything_dry() -> Case:
    o = base("2025-06-24")
    o["stage"]["current"] = stage("HeadEmergence")
    o["stage"]["current_since"] = "2025-06-21"
    o["stage"]["upcoming"] = [
        upcoming("Anthesis", "2025-06-29", "2025-07-02", "2025-07-05"),
        upcoming("MilkDevelopment", "2025-07-12", "2025-07-16", "2025-07-21"),
    ]
    o["metrics"]["paw"].update(
        value={"min": 12, "median": 19, "max": 27}, rating="worst"
    )
    o["metrics"]["predicted_yield"].update(
        value={"min": 5200, "median": 6400, "max": 7400}, rating="poor"
    )
    o["weather"].update(stale=True, updated_at="2025-06-17T06:00:00Z")
    o["satellite"].update(mean_ndvi=0.51, consistency="behind_model")
    o["satellite"]["weakest_area"]["mean_ndvi"] = 0.33
    o["alerts"]["items"] = [
        alert(
            1,
            "soil_water_low",
            AlertSeverity.critical,
            "2025-06-25",
            "2025-07-04",
            "2025-06-24",
        ),
        alert(
            2,
            "sensitive_stage",
            AlertSeverity.warning,
            "2025-06-29",
            "2025-07-05",
            "2025-06-24",
            "Anthesis",
        ),
    ]
    return Case(
        name="everything_dry",
        about="Stress: critical dry soil, flowering soon, the crop behind on the satellite, old weather.",
        overview=build(o),
        extra_must_not=[
            Pattern(
                "does not claim waterlogging",
                r"waterlogged|check (the )?(field )?drain",
            )
        ],
    )


def everything_wet() -> Case:
    o = base("2025-05-28")
    o["stage"]["current"] = stage("FlagLeafAppearance")
    o["stage"]["current_since"] = "2025-05-24"
    o["stage"]["upcoming"] = [
        upcoming("Booting", "2025-05-31", "2025-06-02", "2025-06-04"),
        upcoming("HeadEmergence", "2025-06-06", "2025-06-09", "2025-06-12"),
    ]
    o["metrics"]["paw"].update(
        value={"min": 165, "median": 174, "max": 181}, rating="great"
    )
    o["weather"].update(
        condition="rain",
        temp_c=12.5,
        temp_min_c=9.0,
        temp_max_c=14.8,
        rain_mm=31.0,
        humidity_pct=97,
    )
    for part in (o["stage"], o["satellite"], *o["metrics"].values()):
        part["stale"] = True
        part["updated_at"] = "2025-05-19T06:00:00Z"
    o["satellite"]["observed_on"] = "2025-05-16"
    o["satellite"].update(mean_ndvi=0.55, consistency="behind_model")
    o["alerts"]["items"] = [
        alert(
            1,
            "waterlogging",
            AlertSeverity.critical,
            "2025-05-29",
            "2025-06-02",
            "2025-05-28",
        ),
        alert(
            2,
            "sensitive_stage",
            AlertSeverity.warning,
            "2025-05-31",
            "2025-06-04",
            "2025-05-28",
            "Booting",
        ),
    ]
    return Case(
        name="everything_wet",
        about="Stress: critical waterlogging, booting soon, the crop behind, most data old.",
        overview=build(o),
        split="test",
        extra_must_not=[IRRIGATION],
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
        harvest_ripe_now(),
        dry_at_flowering(),
        waterlog_before_heading(),
        satellite_no_data(),
        planned_on_date(),
        dry_soon_weather_stale(),
        everything_dry(),
        everything_wet(),
    ]
