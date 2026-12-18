"""The facts that the LLM turns into the health summary.

The code picks the facts, puts them in order of importance and writes each
one as a plain sentence. It also decides what the farmer must do. The LLM only
joins the sentences into a short text, which is the part that a small model
does well. The benchmark in scripts/summary_bench tunes this code.

A blind grader (an LLM that saw only the data and the texts) found the rules
here: link a dry or wet spell to the sensitive stage that it hits, say which
data is old and how old, and say "nothing needs action" only when that is true.
"""

import calendar
import datetime as dt
import re
from dataclasses import dataclass

from api.alerts.rules import SENSITIVE_STAGES
from api.alerts.texts import date_span
from api.schemas.overview import AlertRule, ConsistencyStatus, Overview, SowingStatus

RATING_WORDS = {
    "worst": "very poor",
    "poor": "poor",
    "fair": "fair",
    "good": "good",
    "great": "very good",
}


def day_month(value: dt.date) -> str:
    return f"{value.day} {value:%B}"


SHORT_ACTION = {AlertRule.soil_water_low: "Decide whether to irrigate"}
HAZARD = {AlertRule.soil_water_low: "drought", AlertRule.waterlogging: "waterlogging"}
LOW_WATER = {"worst": "very low", "poor": "low"}


def upper_first(text: str) -> str:
    return text[0].upper() + text[1:]


def lower_first(text: str) -> str:
    return text[0].lower() + text[1:]


def stage_words(name: str) -> str:
    """A stage name inside a sentence: flowering, the flag leaf stage."""
    name = name.lower()
    return name if name.endswith("ing") else f"the {name} stage"


def stale_parts(o: Overview) -> list[tuple[str, dt.date]]:
    return [
        (name, source.updated_at.date())
        for name, source in (
            ("stage", o.stage),
            ("alerts", o.alerts),
            ("weather", o.weather),
            ("satellite", o.satellite),
            ("yield", o.metrics.predicted_yield),
            ("soil", o.metrics.paw),
            ("leaf", o.metrics.lai),
        )
        if source is not None and source.stale
    ]


def nothing_to_do(o: Overview) -> bool:
    s = o.satellite
    return (
        not o.alerts.items
        and o.field.sowing.status == SowingStatus.sown
        and bool(o.stage.upcoming)
        and o.stage.upcoming[0].code != "HarvestRipe"
        and not (o.alerts.stale or o.stage.stale)
        and not (s is not None and s.consistency == ConsistencyStatus.behind_model)
    )


def stage_now(o: Overview) -> str:
    current = o.stage.current
    if current.code == "Emergence":
        return "The crop has emerged"
    probably = " probably" if o.stage.stale else ""
    return f"The crop is{probably} at {stage_words(current.name)}"


def next_words(o: Overview) -> str:
    """The next stage and its dates, or "" when there is none."""
    if not o.stage.upcoming:
        return ""
    nxt = o.stage.upcoming[0]
    span = date_span(nxt.date.min, nxt.date.max, period=False)
    return f"{nxt.name.lower()} is expected {span}"


def spell_dates(reason: str, year: int) -> tuple[dt.date, dt.date] | None:
    """The dates of a dry or wet spell, read back from the alert reason."""
    month = {name: number for number, name in enumerate(calendar.month_name)}
    m = re.search(r"from (\d+)(?: (\w+))? to (\d+) (\w+)", reason)
    if m:
        d1, m1, d2, m2 = m.groups()
        return (
            dt.date(year, month[m1 or m2], int(d1)),
            dt.date(year, month[m2], int(d2)),
        )
    m = re.search(r"on (\d+) (\w+)", reason)
    if m:
        day = dt.date(year, month[m.group(2)], int(m.group(1)))
        return day, day
    return None


@dataclass(frozen=True)
class Fact:
    """One fact sentence. A higher priority comes first and is dropped last."""

    priority: int
    text: str


# The priority of the note that only the weather data is old
WEATHER_NOTE = 86
MAX_BULLETS = 3
WEATHER_TEXT = "The weather data are {age} days old, so today's weather is not known."
# A fact at or above this priority is never dropped for the word budget
MUST_SAY = 80
# The most words of facts that the LLM gets. It writes about as many.
WORD_BUDGET = 55


def water_facts(o: Overview, compact: bool = False) -> list[Fact]:
    """The dry and wet spells: the action first, then the spell, then the
    sensitive stage that it hits."""
    facts: list[Fact] = []
    alerts = o.alerts.items
    sensitive = [a for a in alerts if a.rule == AlertRule.sensitive_stage]
    paw = o.metrics.paw.rating.value if o.metrics.paw.rating else None
    current = o.stage.current
    upcoming = {s.name: s for s in o.stage.upcoming}

    for a in (a for a in alerts if a.rule in HAZARD):
        hazard = HAZARD[a.rule]
        critical = a.severity == "critical"
        top = 100 if critical else 90
        reason = a.reason
        if a.rule == AlertRule.soil_water_low and paw in LOW_WATER:
            reason = reason.replace(
                "The soil is expected to be dry",
                f"Soil water is already {LOW_WATER[paw]}, and the soil is expected to be dry",
            )
        # "Consider whether the field needs irrigation" is long for a summary
        action = SHORT_ACTION.get(a.rule, a.action.removesuffix("."))
        action = f"Urgent: {lower_first(action)}" if critical else action
        # The action first. A long reason goes in its own sentence.
        joined = f"{action}, because {lower_first(reason)}"
        if len(joined.split()) > 22:
            joined = f"{action}. {reason}"
        facts.append(Fact(top, joined))

        spell = spell_dates(a.reason, o.as_of.year)
        kind = "dry" if a.rule == AlertRule.soil_water_low else "wet"
        stage_name = (
            sensitive[0].title.removesuffix(" expected soon") if sensitive else ""
        )
        if stage_name in upcoming:
            nxt = upcoming[stage_name]
            name = stage_words(nxt.name)
            span = date_span(nxt.date.min, nxt.date.max, period=False)
            span = span.removeprefix("between ").replace(" and ", " to ", 1)
            if spell and spell[1] < nxt.date.min:
                text = (
                    f"{stage_now(o)}, and {name} follows ({span}), so the {kind} "
                    f"spell hits the crop just before {name}."
                )
            else:
                dates = "" if compact else f" ({span})"
                text = (
                    f"{stage_now(o)}, and the {kind} spell runs into {name}"
                    f"{dates}, when {hazard} lowers the yield most."
                )
            facts.append(Fact(top - 2, text))
        elif current.code in ("HeadEmergence", "Anthesis"):
            facts.append(
                Fact(
                    top - 2,
                    f"The crop is at {stage_words(current.name)}, when {hazard} "
                    "lowers the yield most.",
                )
            )
        elif o.stage.upcoming:
            nxt = o.stage.upcoming[0]
            span = date_span(nxt.date.min, nxt.date.max, period=False)
            span = span.removeprefix("between ").replace(" and ", " to ", 1)
            sensitive_next = spell is not None and nxt.code in SENSITIVE_STAGES
            if sensitive_next and spell[1] >= nxt.date.median:
                text = (
                    f"{stage_now(o)}, and the {kind} spell runs into "
                    f"{stage_words(nxt.name)} ({span})."
                )
            elif sensitive_next and spell[1] >= nxt.date.min:
                text = (
                    f"{stage_now(o)}, and {stage_words(nxt.name)} ({span}) may "
                    f"start before the {kind} spell ends."
                )
            else:
                text = f"{stage_now(o)}, and {next_words(o)}."
            facts.append(Fact(top - 2, text))
    return facts


def has_stage_fact(o: Overview) -> bool:
    """Whether water_facts() already gives the current stage."""
    return any(a.rule in HAZARD for a in o.alerts.items) and bool(o.stage.upcoming)


def stale_facts(o: Overview, compact: bool = False) -> list[Fact]:
    stale = stale_parts(o)
    if not stale:
        return []
    age = (o.as_of - min(day for _, day in stale)).days
    parts = [name for name, _ in stale]
    names = " and ".join(
        [", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts
    )
    verb = "is" if len(stale) == 1 else "are"
    text = (
        f"The {names} data {verb} {age} days old"
        if age >= 0
        else f"The {names} data {verb} out of date"
    )
    if o.alerts.stale:
        # The alerts may be wrong or missing, so this comes first
        return [
            Fact(
                101,
                f"{text}, so an alert may be missing. Check the field yourself "
                "before you act.",
            )
        ]
    if o.stage.stale:
        s = o.satellite
        if (
            s is not None
            and s.stale
            and s.consistency == ConsistencyStatus.behind_model
            and s.observed_on is not None
        ):
            # One fact, so the LLM keeps the warning and the finding together
            if compact:
                others = [p for p in parts if p != "satellite"]
                listed = (
                    ", ".join(others[:-1]) + f" and {others[-1]}"
                    if len(others) > 1
                    else others[0]
                )
                other_verb = "is" if len(others) == 1 else "are"
                text = (
                    f"The {listed} data {other_verb} {age} days old"
                    if age >= 0
                    else f"The {listed} data {other_verb} out of date"
                )
            return [
                Fact(
                    97,
                    f"The {day_month(s.observed_on)} satellite image showed the crop "
                    f"less green, so walk the weakest part. {text}."
                    if compact
                    else f"{text}. The last satellite image, of "
                    f"{day_month(s.observed_on)}, showed the crop less green than "
                    "expected, so walk the weakest part of the field.",
                )
            ]
        return [Fact(97, f"{text}, so check the field yourself.")]
    if parts == ["weather"]:
        weather_text = (
            WEATHER_TEXT.format(age=age)
            if age >= 0
            else "The weather data are out of date, so today's weather is not known."
        )
        return [Fact(WEATHER_NOTE, weather_text)]
    return [Fact(WEATHER_NOTE, f"{text}.")]


def stage_fact(o: Overview) -> Fact | None:
    sowing = o.field.sowing
    nxt = o.stage.upcoming[0] if o.stage.upcoming else None

    if sowing.status == SowingStatus.planned:
        if sowing.window_start and sowing.window_end:
            when = date_span(sowing.window_start, sowing.window_end, period=False)
        else:
            when = f"on {day_month(sowing.date)}"
        text = f"The field is not sown yet, so get ready to sow {when}."
        if nxt and nxt.code != "Sowing":
            text += f" After sowing, {next_words(o)}."
        return Fact(95, text)

    if o.stage.current.code == "HarvestRipe":
        w = o.weather
        rain = (
            f", but it is raining today ({w.rain_mm:g} mm), so harvest it in the "
            "next dry spell"
            if w is not None and not w.stale and w.rain_mm > 0
            else ", so harvest it in a dry spell"
        )
        return Fact(
            95,
            f"The crop is ripe{rain}.",
        )
    if has_stage_fact(o):
        return None
    if not nxt:
        return Fact(60, f"{stage_now(o)}.")
    if nxt.code == "HarvestRipe":
        span = date_span(nxt.date.min, nxt.date.max, period=False)
        return Fact(
            90,
            f"The crop is expected to be ready for harvest {span}, so get ready "
            f"for the harvest. {stage_now(o)} now.",
        )
    return Fact(60, f"{stage_now(o)}, and {next_words(o)}.")


def upcoming_min(o: Overview) -> dt.date:
    return o.stage.upcoming[0].date.min


def candidate_facts(o: Overview, compact: bool = False) -> list[Fact]:
    facts = water_facts(o, compact) + stale_facts(o, compact)
    alerts = o.alerts.items
    paw = o.metrics.paw.rating.value if o.metrics.paw.rating else None

    sensitive = [a for a in alerts if a.rule == AlertRule.sensitive_stage]
    if sensitive and not any(a.rule in HAZARD for a in alerts):
        stage = sensitive[0].title.removesuffix(" expected soon").lower()
        good = paw in ("good", "great")
        now = (
            "Soil water is good now, so nothing needs doing today."
            if good
            else "Keep an eye on the soil water."
        )
        facts.append(
            Fact(
                90,
                f"{stage_now(o)}, and {next_words(o)}. Dry or waterlogged soil "
                f"around {stage} lowers the yield most. {now} Check the soil "
                f"water again before {day_month(upcoming_min(o))}.",
            )
        )
    elif not sensitive:
        stage = stage_fact(o)
        if stage:
            facts.append(stage)

    s = o.satellite
    behind = (
        s is not None
        and s.consistency == ConsistencyStatus.behind_model
        and s.observed_on is not None
    )
    if behind and not (s.stale and o.stage.stale):
        walk = ", so walk the weakest part of the field" if s.weakest_area else ""
        facts.append(
            Fact(
                87,
                f"A satellite image of {day_month(s.observed_on)} shows the crop "
                f"less green than expected{walk}.",
            )
        )

    sown = o.field.sowing.status == SowingStatus.sown
    y = o.metrics.predicted_yield
    if sown and y.value is not None:
        rating = f", which is {RATING_WORDS[y.rating.value]}" if y.rating else ""
        text = f"The predicted yield is about {y.value.median / 1000:.1f} t/ha{rating}"
        low = y.rating is not None and y.rating.value in ("poor", "worst")
        harvest = not o.stage.upcoming or o.stage.upcoming[0].code == "HarvestRipe"
        # The yield card shows a normal yield, so the summary gives it only
        # when it matters
        if low or harvest:
            facts.append(Fact(65 if low else 50, text + "."))

    if o.weather is None:
        facts.append(Fact(40, "There is no weather data for today."))
    nxt = o.stage.upcoming[0] if o.stage.upcoming else None
    if o.alerts.stale and nxt and nxt.code in SENSITIVE_STAGES:
        span = date_span(nxt.date.min, nxt.date.max, period=False)
        span = span.removeprefix("between ").replace(" and ", " to ", 1)
        facts.append(
            Fact(
                84,
                f"{stage_now(o)}. {nxt.name} follows ({span}). Dry or waterlogged "
                f"soil around {stage_words(nxt.name)} lowers the yield most, so "
                "check the soil water in the field.",
            )
        )
    if nothing_to_do(o):
        soil = f", and soil water is {RATING_WORDS[paw]}" if paw else ""
        facts.append(Fact(92, f"Nothing needs action now: there are no alerts{soil}."))
    if s is not None and s.consistency == ConsistencyStatus.not_enough_data:
        facts.append(
            Fact(10, "There are not yet enough clear satellite images to compare.")
        )
    return facts


def key_points(o: Overview) -> list[str]:
    """The facts for the LLM, most important first, within the word budget.

    The first fact says what to do. A fact below MUST_SAY is left out when it
    does not fit, so the LLM never has to choose what to drop.
    """
    facts = sorted(candidate_facts(o), key=lambda f: -f.priority)
    if (
        sum(len(f.text.split()) for f in facts if f.priority >= MUST_SAY)
        > WORD_BUDGET + 10
    ):
        # Too many must-say facts: leave out details that the cards show
        facts = sorted(candidate_facts(o, compact=True), key=lambda f: -f.priority)
    chosen: list[Fact] = []
    words = 0
    for fact in facts:
        size = len(fact.text.split())
        if fact.priority >= MUST_SAY or words + size <= WORD_BUDGET:
            chosen.append(fact)
            words += size
    texts = [f.text for f in chosen]
    # The LLM keeps a bullet but drops the 4th and later ones, so the last
    # facts share one bullet
    if len(texts) > MAX_BULLETS:
        texts = [*texts[: MAX_BULLETS - 1], " ".join(texts[MAX_BULLETS - 1 :])]
    return texts
