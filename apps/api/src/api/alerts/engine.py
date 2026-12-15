"""The open alerts of a field, from the newest finished job (S6-31).

The overview runs the rules of api.alerts.rules on the job's daily rows each
time it is read, so nothing is stored: the alerts change with the demo date
and with each new job. The ids are the place of an alert in the list.
"""

import datetime as dt
import statistics
from collections import defaultdict

from api.alerts.rules import (
    SENSITIVE_STAGES,
    WINDOW_DAYS,
    AlertDict,
    SoilWaterDay,
    sensitive_stage_ahead,
    soil_water_low,
    waterlogging,
)
from api.alerts.texts import alert_parts
from api.crop.soils import SoilLimits
from api.results import FinishedJob, date_range, stage_dates, timeline_days
from api.schemas.common import DateRange
from api.schemas.overview import Alert, AlertRule, AlertSeverity

SEVERITY_ORDER = {
    AlertSeverity.critical: 0,
    AlertSeverity.warning: 1,
    AlertSeverity.info: 2,
}


def field_alerts(
    job: FinishedJob, demo_date: dt.date, soil: SoilLimits | None
) -> list[Alert]:
    """Return the alerts of a job on the demo date, most severe first.

    Without soil limits (an unknown soil), the soil water rules are left out.
    """
    found: list[AlertDict] = []
    if soil is not None:
        # Only the days of the rule's window, so a read does not build the season
        window = timeline_days(
            job, demo_date, demo_date + dt.timedelta(days=WINDOW_DAYS)
        )
        found += soil_water_low(window, soil.available_water_mm, demo_date)
        found += waterlogging(median_soil_water(job), soil.layers, demo_date)
    stage = sensitive_stage_ahead(sensitive_stage_ranges(job), demo_date)
    if stage is not None:
        found.append(stage)

    found.sort(key=lambda a: (SEVERITY_ORDER[a["severity"]], a["start_date"]))
    uncertainty = (
        f"Based on {seasons(len(job.runs))}. The real weather can move the dates."
    )
    alerts = []
    for number, alert in enumerate(found, start=1):
        title, reason, action = alert_parts(alert)
        alerts.append(
            Alert(
                id=number,
                rule=AlertRule(alert["type"]),
                severity=alert["severity"],
                title=title,
                reason=reason,
                action=action,
                uncertainty=uncertainty,
                opened_on=demo_date,
            )
        )
    return alerts


def seasons(count: int) -> str:
    if count == 1:
        return "one simulated weather season"
    return f"{count} simulated weather seasons"


def median_soil_water(job: FinishedJob) -> list[SoilWaterDay]:
    """Return the median volumetric water of each layer per day over the runs."""
    by_date: dict[dt.date, list[list[float]]] = defaultdict(list)
    for run in job.runs:
        for row in job.days[run.id]:
            if row.sw and None not in row.sw:
                by_date[row.date].append(row.sw)
    days = []
    for date in sorted(by_date):
        layers = by_date[date]
        depth = min(len(sw) for sw in layers)
        days.append(
            SoilWaterDay(
                date=date,
                sw=[statistics.median(sw[i] for sw in layers) for i in range(depth)],
            )
        )
    return days


def sensitive_stage_ranges(job: FinishedJob) -> dict[str, DateRange]:
    """Return the start date range of each sensitive stage over the runs."""
    per_run = [stage_dates(job.days[run.id]) for run in job.runs]
    ranges = {}
    for code in SENSITIVE_STAGES:
        dates = [run_dates[code] for run_dates in per_run if code in run_dates]
        if dates:
            ranges[code] = date_range(dates)
    return ranges
