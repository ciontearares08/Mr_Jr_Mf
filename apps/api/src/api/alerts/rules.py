"""Alert rules for crop development.

Each rule returns its alerts as AlertDict, the shape that the alerts engine
(S6-31) stores and that api.alerts.texts turns into text for the farmer. The
soil water rules (S5-38) return the same shape.
"""

import datetime as dt
from typing import NotRequired, TypedDict

from api.schemas.common import DateRange


class AlertDict(TypedDict):
    """One alert from a rule."""

    type: str
    severity: str
    start_date: dt.date
    end_date: dt.date
    value: float
    # Only for sensitive_stage: the stage code from stages.json
    stage: NotRequired[str]


# The stages from DoubleRidge to Anthesis in stages.json, in season order.
# Stress in this period hurts the yield most. Tillering also lies between them
# but is not a sensitive stage, so it opens no alert.
SENSITIVE_STAGES = (
    "DoubleRidge",
    "MaximumSpikeletPrimordia",
    "StemExtension",
    "FlagLeafAppearance",
    "Booting",
    "HeadEmergence",
    "Anthesis",
)

SENSITIVE_STAGE_WINDOW_DAYS = 14


def sensitive_stage_ahead(
    stages: dict[str, DateRange],
    demo_date: dt.date,
) -> AlertDict | None:
    """Alert when a sensitive stage is expected within the next 14 days.

    stages: the date range of each stage across the ensemble runs, by stage
    code. A stage counts when its median date is from the demo date to 14 days
    after it. When several stages count, the first in the season wins. None
    when no stage is near.
    """
    for code in SENSITIVE_STAGES:
        dates = stages.get(code)
        if dates is None:
            continue
        days_until_stage = (dates.median - demo_date).days
        if 0 <= days_until_stage <= SENSITIVE_STAGE_WINDOW_DAYS:
            return {
                "type": "sensitive_stage",
                "severity": "warning",
                "stage": code,
                "start_date": dates.min,
                "end_date": dates.max,
                "value": days_until_stage,
            }
    return None
