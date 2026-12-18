"""Text for the farmer: one title and one sentence per alert, and a summary.

alert_text() works on a rule result (AlertDict in api.alerts.rules), so the
dates in the sentence are the alert's own. alert_parts() gives the same text
as a reason and an action, for the overview's alert cards (S6-31), and
field_summary() reads the reason back from the overview.
"""

import datetime as dt

from api.alerts.rules import AlertDict
from api.results import stage_defs
from api.schemas.overview import AlertRule, ConsistencyStatus, Overview


def day_month(day: dt.date) -> str:
    """5 June, not 05 June."""
    return f"{day.day} {day:%B}"


def date_span(start: dt.date, end: dt.date, *, period: bool) -> str:
    """The dates of an alert in words.

    period: True for something that lasts ("from 3 to 6 June"), False for a
    date that is only known to lie in the range ("between 3 and 6 June").
    """
    if start == end:
        return f"on {day_month(start)}"
    first, middle = ("from", "to") if period else ("between", "and")
    if (start.year, start.month) == (end.year, end.month):
        return f"{first} {start.day} {middle} {day_month(end)}"
    return f"{first} {day_month(start)} {middle} {day_month(end)}"


def stage_name(code: str) -> str:
    """The farmer name of a stage code from stages.json, e.g. Flowering."""
    for stage in stage_defs():
        if stage.code == code:
            return stage.name
    return code


def alert_text(alert: AlertDict) -> tuple[str, str]:
    """Return a short title and one sentence for a rule result."""
    title, reason, action = alert_parts(alert)
    return title, f"{reason} {action}"


def alert_parts(alert: AlertDict) -> tuple[str, str, str]:
    """Return the title, the reason and the action for a rule result.

    The overview shows the reason and the action apart (S6-31).
    """
    start, end = alert["start_date"], alert["end_date"]

    if alert["type"] == AlertRule.soil_water_low:
        return (
            "Low soil water",
            f"The soil is expected to be dry {date_span(start, end, period=True)}.",
            "Consider whether the field needs irrigation.",
        )

    if alert["type"] == AlertRule.waterlogging:
        return (
            "Waterlogging risk",
            (
                "The soil is expected to be waterlogged "
                f"{date_span(start, end, period=True)}."
            ),
            "Check the field drainage.",
        )

    if alert["type"] == AlertRule.sensitive_stage:
        name = stage_name(alert["stage"])
        return (
            f"{name} expected soon",
            f"{name} is expected {date_span(start, end, period=False)}.",
            "Drought or waterlogging around this stage lowers the yield most.",
        )

    raise ValueError(f"Unsupported alert type: {alert['type']}")


def field_summary(overview: Overview) -> str:
    """Two or three sentences: the current stage, the next stage and its
    dates, and the most severe open alert."""
    sentences = [f"The crop is at {overview.stage.current.name}."]

    if overview.stage.upcoming:
        next_stage = overview.stage.upcoming[0]
        dates = next_stage.date
        sentences.append(
            f"The next stage, {next_stage.name}, is expected "
            f"{date_span(dates.min, dates.max, period=False)}."
        )

    if overview.alerts.items:
        # The overview lists the open alerts most severe first
        most_severe = overview.alerts.items[0]
        sentences.append(f"{most_severe.title}: {most_severe.reason}")
    else:
        sentences.append("There are no open alerts.")

    satellite = getattr(overview, "satellite", None)
    if (
        satellite is not None
        and satellite.consistency == ConsistencyStatus.behind_model
        and satellite.observed_on is not None
    ):
        sentences.append(
            f"The {day_month(satellite.observed_on)} satellite image shows "
            "the crop less green than expected."
        )

    return " ".join(sentences)
