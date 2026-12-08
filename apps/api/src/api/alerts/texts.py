
"""Farmer-facing text for crop alerts."""

from api.schemas.overview import Alert, AlertRule, Overview


def alert_text(alert: Alert) -> tuple[str, str]:
    """Return a short title and sentence for a farmer-facing alert."""

    if alert.rule == AlertRule.soil_water_low:
        return (
            "Low soil water",
            "Soil water is low. Consider whether irrigation is needed.",
        )

    if alert.rule == AlertRule.waterlogging:
        return (
            "Waterlogging risk",
            "Excess water may affect crop development. Check field drainage.",
        )

    if alert.rule == AlertRule.sensitive_stage:
        return (
            "Sensitive growth stage approaching",
            alert.reason,
        )

    raise ValueError(f"Unsupported alert rule: {alert.rule}")



def field_summary(overview: Overview) -> str:
    """Build a short template summary of the field status."""

    current_stage = overview.stage.current.name
    sentences = [f"The crop is currently at {current_stage}."]

    if overview.stage.upcoming:
        next_stage = overview.stage.upcoming[0]
        date_range = next_stage.date

        sentences.append(
            f"The next stage is {next_stage.name}, expected between "
            f"{date_range.min:%d %B} and {date_range.max:%d %B}."
        )
    else:
        sentences.append("There are no upcoming growth stages available.")

    if overview.alerts.items:
        most_severe = overview.alerts.items[0]
        title, sentence = alert_text(most_severe)
        sentences.append(f"{title}: {sentence}")
    else:
        sentences.append("There are currently no active alerts.")

    return " ".join(sentences)
