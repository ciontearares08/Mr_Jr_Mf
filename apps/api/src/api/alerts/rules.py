"""Alert rules for crop development."""

import datetime as dt

from api.schemas.common import DateRange

SENSITIVE_STAGES = (
    "DoubleRidge",
    "MaximumSpikeletPrimordia",
    "FlagLeafAppearance",
    "Anthesis",
)

SENSITIVE_STAGE_WINDOW_DAYS = 14


def sensitive_stage_ahead(
    stages: dict[str, DateRange],
    demo_date: dt.date,
) -> bool:
    """Return whether a sensitive growth stage is expected within 14 days."""
    for stage_code in SENSITIVE_STAGES:
        stage_dates = stages.get(stage_code)

        if stage_dates is None:
            continue

        days_until_stage = (stage_dates.median - demo_date).days

        if 0 <= days_until_stage <= SENSITIVE_STAGE_WINDOW_DAYS:
            return True

    return False
