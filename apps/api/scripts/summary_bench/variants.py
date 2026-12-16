"""Prompt variants to compare with --variant.

A variant is a system prompt and a function that turns an overview into the
user message. "app" is the prompt that the app uses (api.summary.prompt). "json" is the
first app prompt, which gave the LLM all the data as JSON.
Add a variant here to try a change, and move the winner into the app.
"""

import json
from collections.abc import Callable

from api.alerts.texts import date_span
from api.schemas.overview import ConsistencyStatus, Overview, SowingStatus
from api.summary import prompt

Variant = tuple[str, Callable[[Overview], str | list[dict[str, str]]]]

RATING_WORDS = {
    "worst": "very poor",
    "poor": "poor",
    "fair": "fair",
    "good": "good",
    "great": "very good",
}


def day_month(value) -> str:
    return f"{value.day} {value:%B}"


def key_points(o: Overview) -> list[str]:
    """The facts as short plain sentences, most important first.

    The code picks the facts and their order. The LLM only has to write them
    as a short text, which is the part a small model does well.
    """
    points: list[str] = []
    stale = [
        name
        for name, source in (
            ("growth stage", o.stage),
            ("alerts", o.alerts),
            ("weather", o.weather),
            ("satellite", o.satellite),
            ("crop status", o.metrics.predicted_yield),
        )
        if source is not None and source.stale
    ]

    for number, a in enumerate(o.alerts.items, start=1):
        points.append(
            f"Alert {number} ({a.severity.value}): {a.title}. {a.reason} "
            f"Action: {a.action}"
        )

    if o.satellite is not None:
        s = o.satellite
        if s.consistency == ConsistencyStatus.behind_model:
            weak = (
                " One part of the field is weaker than the rest."
                if s.weakest_area
                else ""
            )
            points.append(
                f"Satellite image of {day_month(s.observed_on)}: the crop looks "
                f"behind what was expected.{weak}"
            )
        elif s.consistency == ConsistencyStatus.not_enough_data:
            points.append("Satellite: no clear image yet, so no comparison.")

    if stale:
        points.append(
            f"Out of date: the {', '.join(stale)} data is old, so it may not be "
            "correct today. Say so."
        )
    sowing = o.field.sowing
    if sowing.status == SowingStatus.planned:
        if sowing.window_start and sowing.window_end:
            when = date_span(sowing.window_start, sowing.window_end, period=False)
        else:
            when = f"on {day_month(sowing.date)}"
        points.append(f"The field is not sown yet. Sowing is planned {when}.")
    else:
        points.append(
            f"The crop is at {o.stage.current.name} "
            f"(since {day_month(o.stage.current_since)})."
        )
    if o.stage.upcoming:
        nxt = o.stage.upcoming[0]
        points.append(
            f"Next stage: {nxt.name}, expected "
            f"{date_span(nxt.date.min, nxt.date.max, period=False)}."
        )
    elif sowing.status == SowingStatus.sown:
        points.append("This is the last stage of the season.")

    y = o.metrics.predicted_yield
    if y.value is not None:
        rating = f" ({RATING_WORDS[y.rating.value]})" if y.rating else ""
        points.append(
            f"Predicted yield: about {y.value.median / 1000:.1f} t/ha{rating}."
        )
    paw = o.metrics.paw
    if paw.rating is not None:
        points.append(f"Soil water: {RATING_WORDS[paw.rating.value]}.")

    if not o.alerts.items:
        points.append("There are no alerts. Nothing needs action now.")
    if o.weather is None:
        points.append("There is no weather data for today. Do not mention the weather.")
    return points


def brief_message(o: Overview) -> str:
    lines = "\n".join(f"- {p}" for p in key_points(o))
    return f"Facts, most important first:\n{lines}\n\nWrite the summary."


BRIEF_SYSTEM = """\
You write a short crop health summary for a farmer, from a list of facts.

Rules:
- 2 to 4 short sentences, at most 60 words, plain English.
- Keep the order of the facts: the first fact goes in the first sentence.
- If there is an alert, give its dates and its action.
- Give the next stage and its dates.
- Use only the facts. Do not add numbers, dates, advice or reasons.
- If a fact says data is out of date, say that.
- Plain text only. No lists, headings, bold or introduction."""


EXAMPLE_FACTS = """\
Facts, most important first:
- Alert 1 (warning): Waterlogging risk. The soil is expected to be waterlogged \
from 2 to 5 May. Action: Check the field drainage.
- The crop is at Booting (since 28 April).
- Next stage: Heading, expected between 8 and 12 May.
- Predicted yield: about 7.4 t/ha (fair).
- Out of date: the satellite data is old, so it may not be correct today. Say so.

Write the summary."""

EXAMPLE_SUMMARY = (
    "The soil is expected to be waterlogged from 2 to 5 May, so check the field "
    "drainage. The crop is at booting, and heading is expected between 8 and 12 "
    "May. The predicted yield is about 7.4 t/ha. The satellite data is out of date."
)


def few_shot_message(o: Overview) -> str:
    return (
        f"Example:\n{EXAMPLE_FACTS}\n\nSummary: {EXAMPLE_SUMMARY}\n\n"
        f"Now the real field.\n{brief_message(o)}"
    )


VARIANTS: dict[str, Variant] = {
    "app": (prompt.SYSTEM_PROMPT, prompt.user_message),
    "brief": (BRIEF_SYSTEM, brief_message),
    "brief-shot": (BRIEF_SYSTEM, few_shot_message),
}


# Round 2: facts as finished plain sentences with no labels, small facts merged,
# and the example in the system prompt.


def key_points2(o: Overview) -> list[str]:
    points: list[str] = []
    for a in o.alerts.items:
        urgent = "Urgent: " if a.severity == "critical" else ""
        points.append(f"{urgent}{a.reason} {a.action}")

    s = o.satellite
    if s is not None and s.consistency == ConsistencyStatus.behind_model:
        weak = (
            ", and one part of the field is weaker than the rest"
            if s.weakest_area
            else ""
        )
        points.append(
            f"The satellite image of {day_month(s.observed_on)} shows the crop is "
            f"behind what was expected{weak}."
        )

    stale = [
        name
        for name, source in (
            ("growth stage", o.stage),
            ("alerts", o.alerts),
            ("weather", o.weather),
            ("satellite", o.satellite),
            ("crop forecast", o.metrics.predicted_yield),
        )
        if source is not None and source.stale
    ]
    if stale:
        points.append(
            f"Some data is out of date ({', '.join(stale)}), so it may not be "
            "correct today."
        )

    sowing = o.field.sowing
    nxt = o.stage.upcoming[0] if o.stage.upcoming else None
    after = (
        f"{nxt.name} is expected {date_span(nxt.date.min, nxt.date.max, period=False)}"
        if nxt
        else ""
    )
    if sowing.status == SowingStatus.planned:
        if sowing.window_start and sowing.window_end:
            when = date_span(sowing.window_start, sowing.window_end, period=False)
        else:
            when = f"on {day_month(sowing.date)}"
        points.append(
            f"The field is not sown yet: sowing is planned {when}, and after that "
            f"{after[0].lower() + after[1:]}."
        )
    elif nxt and any(a.title.startswith(nxt.name) for a in o.alerts.items):
        # An alert already gives the next stage and its dates
        points.append(f"The crop is at {o.stage.current.name}.")
    elif nxt:
        points.append(
            f"The crop is at {o.stage.current.name}, and {after[0].lower() + after[1:]}."
        )
    else:
        points.append(
            f"The crop is at {o.stage.current.name}, the last stage of the season."
        )

    y, paw = o.metrics.predicted_yield, o.metrics.paw
    parts = []
    if y.value is not None:
        rating = f" ({RATING_WORDS[y.rating.value]})" if y.rating else ""
        parts.append(
            f"the predicted yield is about {y.value.median / 1000:.1f} t/ha{rating}"
        )
    if paw.rating is not None:
        parts.append(f"soil water is {RATING_WORDS[paw.rating.value]}")
    if parts:
        text = " and ".join(parts)
        points.append(text[0].upper() + text[1:] + ".")

    if not o.alerts.items:
        points.append("Nothing needs action now.")
    return points


SYSTEM2 = """\
You turn a list of facts about a wheat field into a short summary for the \
farmer.

Rules:
- Write 3 or 4 sentences, at most 60 words. Join short facts into one sentence.
- The first sentence gives the first fact. Keep the order of the facts.
- Keep every date and action exactly as given.
- Use only the given facts. Do not add numbers, dates, weather, advice or reasons.
- Write plain text. Do not copy labels and do not use lists or bold.

Example of the style. Its facts are made up: never use them in your answer.
Facts:
- Urgent: The soil is expected to be waterlogged from 2 to 5 May. Check the field drainage.
- The crop is at Booting, and heading is expected between 8 and 12 May.
- The predicted yield is about 7.4 t/ha (fair) and soil water is poor.
Summary: The soil is expected to be waterlogged from 2 to 5 May, so check the \
field drainage now. The crop is at booting, and heading is expected between 8 \
and 12 May. The predicted yield is about 7.4 t/ha, which is fair."""

SYSTEM2_NO_EXAMPLE = SYSTEM2.split("\n\nExample")[0]


def message2(o: Overview) -> str:
    lines = "\n".join(f"- {p}" for p in key_points2(o))
    return f"Facts:\n{lines}\nSummary:"


VARIANTS["facts2"] = (SYSTEM2, message2)
VARIANTS["facts2-noex"] = (SYSTEM2_NO_EXAMPLE, message2)


# Round 3 is the app prompt ("app"): the facts of api.summary.facts.
# The app prompt with a made-up example. It scored the same, but the model
# copied the example now and then, with its dates, so the app has none.
EXAMPLE = """The example below only shows the style. Its facts are made up and belong \
to another field: never use them in your answer.
<example>
Facts:
- Check the field drainage, because the soil is expected to be waterlogged \
from 2 to 5 May.
- The crop is at tillering, and stem extension is expected between 8 and 12 May.
- The weather data is 6 days old.
Summary: Check the field drainage, because the soil is expected to be \
waterlogged from 2 to 5 May. The crop is at tillering, and stem extension is \
expected between 8 and 12 May. The weather data is 6 days old.
</example>"""
VARIANTS["app-example"] = (
    prompt.SYSTEM_PROMPT + "\n\n" + EXAMPLE,
    prompt.user_message,
)


# Round 0: the first app prompt, with all the data as JSON


JSON_SYSTEM = f"""\
You write the health summary at the top of a wheat field's overview page. \
The reader is a farmer who wants the main point in a few seconds.

Rules:
- Write 2 to 4 short sentences, {prompt.MAX_WORDS} words at most, in plain English.
- Start with the most important point. If there are alerts, the most severe \
alert and its action come first.
- Say the current growth stage and when the next stage is expected.
- Use only the facts in the data. Do not add numbers, dates, causes or advice \
that the data does not contain.
- Do not use technical words such as LAI, leaf area index, PAW, NDVI, Zadoks, \
APSIM, ensemble, simulation or median.
- If a part of the data is out of date, say so.
- If there are no alerts, say that nothing needs action now.
- Write plain text only: no headings, lists, bold or emoji, and no \
introduction such as "Here is the summary".
"""


def json_message(o: Overview) -> str:
    data = json.dumps(prompt.summary_facts(o), indent=1, ensure_ascii=False)
    return f"The field data:\n{data}\n\nWrite the health summary."


VARIANTS["json"] = (JSON_SYSTEM, json_message)


# The same example as an earlier chat turn, not in the system prompt
EXAMPLE_FACTS = EXAMPLE.split("Facts:\n", 1)[1].split("\nSummary:", 1)[0]
EXAMPLE_SUMMARY = EXAMPLE.split("Summary: ", 1)[1].split("\n</example>", 1)[0]


def turns_message(o: Overview) -> list[dict[str, str]]:
    return [
        {"role": "user", "content": f"Facts:\n{EXAMPLE_FACTS}\nSummary:"},
        {"role": "assistant", "content": EXAMPLE_SUMMARY},
        {"role": "user", "content": prompt.user_message(o)},
    ]


VARIANTS["app-turns"] = (prompt.SYSTEM_PROMPT, turns_message)
