"""The overview and timeline of a field, from its newest finished job (S4-33).

These routes replace /stub/overview, /stub/timeline and /stub/timeline/details
and return the same models. Today is the demo date D from app_settings.

The overview rates its metrics with api.crop.ratings (S5-32), runs the
alert rules on the job's daily rows (S6-31, api.alerts.engine), and compares
stored clear Sentinel-2 NDVI against simulated LAI (S6-37,
api.satellite.consistency). All are worked out on each read, so no table
stores them. A metric is not rated when it has no value, and the water
ratings and alerts need a known soil (api.crop.soils).
"""

import datetime as dt

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from api.alerts.engine import field_alerts
from api.auth.permissions import require_role
from api.crop.ratings import rate
from api.crop.soils import SoilLimits, job_soil
from api.db.models.field import Field
from api.db.models.field_member import FieldRole
from api.db.models.weather_daily import WeatherDaily
from api.jobs.field_jobs import current_inputs_hash
from api.jobs.status import (
    current_job_runs,
    demo_date_of,
    job_error,
    job_status,
    newest_job_runs,
)
from api.results import (
    DETAIL_UNITS,
    RESULTS_VERSION,
    UNITS,
    FinishedJob,
    StageDef,
    daily_series,
    date_range,
    farmer_stages,
    finished_job,
    float_range,
    newest_finished_job,
    range_on,
    stage_dates,
    timeline_days,
)
from api.routers.auth import CurrentUser, DbSession
from api.satellite.consistency import satellite_overview
from api.schemas.common import FloatRange, Rating, Stage
from api.schemas.job import JobStatus, PendingJob
from api.schemas.overview import (
    Alerts,
    FieldInfo,
    Metric,
    Metrics,
    Overview,
    Sowing,
    SowingStatus,
    StageInfo,
    UpcomingStage,
    Weather,
)
from api.schemas.timeline import (
    StageBasis,
    StageStatus,
    Timeline,
    TimelineDay,
    TimelineDetails,
    TimelineStage,
)
from api.settings import get_demo_date
from api.summary.store import health_summary

router = APIRouter(prefix="/fields", tags=["fields"])

# The stage code of flowering in stages.json, where the LAI is rated
FLOWERING = "Anthesis"


def finished_job_or_409(db: DbSession, field_id: int) -> FinishedJob:
    job = newest_finished_job(db, field_id)
    if job is None:
        raise HTTPException(status.HTTP_409_CONFLICT, no_results_yet(db, field_id))
    return job


def no_results_yet(db: DbSession, field_id: int) -> str:
    """Say why the field has no results yet, and what to do about it.

    A failed job is not retried by itself, so the message says why it failed.
    The web app shows the message as it is, so it names no API route. The owner
    starts a new run with POST /fields/{id}/jobs.
    """
    runs = newest_job_runs(db, field_id)
    message = "This field has no finished simulation yet."
    if not runs:
        return f"{message} The owner can start one."
    if job_status(runs) == JobStatus.failed:
        reason = (job_error(runs) or "No reason was stored").rstrip(".")
        return f"{message} The last run failed: {reason}. The owner can start it again."
    return f"{message} The newest run is {job_status(runs)}. Try again in a moment."


def is_stale(job: FinishedJob, demo_date: dt.date) -> bool:
    """A job is stale when it ran for another demo date than today's, or when
    it was stored from an older sim output (see RESULTS_VERSION)."""
    if job.results_version != RESULTS_VERSION:
        return True
    return job.demo_date is not None and job.demo_date != demo_date


def shown_job(
    db: DbSession, field: Field, demo_date: dt.date
) -> tuple[FinishedJob, PendingJob | None]:
    """Return the job whose results a page shows, and the job the page waits for.

    The current job is the one queue_job gives for the field's inputs today,
    found by its inputs_hash. The newest job by creation time is not always
    it: when the demo date moves back, queue_job reuses an older finished job,
    and that job is never the newest again.

    - The current job is done: show it, nothing is pending.
    - It is queued, running or failed: show the newest finished job, which is
      stale, and return the current job as pending, so the page can poll it or
      show why it failed.
    - The field has no job for today's inputs yet: show the newest finished
      job, nothing is pending.
    """
    runs = current_job_runs(db, field.id, current_inputs_hash(db, field, demo_date))
    if runs and job_status(runs) == JobStatus.done:
        return finished_job(db, runs[0].job_id), None
    job = finished_job_or_409(db, field.id)
    if not runs:
        return job, None
    return job, PendingJob(
        id=runs[0].job_id,
        status=job_status(runs),
        error=job_error(runs),
        demo_date=demo_date_of(runs),
        created_at=min(run.created_at for run in runs),
    )


def stage_model(stage: StageDef) -> Stage:
    return Stage(code=stage.code, name=stage.name, zadoks=stage.zadoks)


class StageStarts:
    """The start dates of the farmer stages over all runs of a job."""

    def __init__(self, job: FinishedJob) -> None:
        per_run = [stage_dates(job.days[run.id]) for run in job.runs]
        self.runs_total = len(per_run)
        self.stages: list[tuple[StageDef, list[dt.date]]] = []
        for stage in farmer_stages():
            dates = [dates[stage.code] for dates in per_run if stage.code in dates]
            if dates:
                self.stages.append((stage, dates))

    def current(self, demo_date: dt.date) -> tuple[StageDef, dt.date]:
        """Return the stage the crop is in on demo_date, and its median start.

        Before sowing, the crop is in no stage yet, so this returns the first
        stage (Sowing) with its date in the future.
        """
        if not self.stages:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Simulation results have no recorded growth stages.",
            )
        current = self.stages[0]
        for stage, dates in self.stages:
            if date_range(dates).median <= demo_date:
                current = (stage, dates)
        stage, dates = current
        return stage, date_range(dates).median


@router.get("/{field_id}/overview", response_model=Overview)
def field_overview(field_id: int, user: CurrentUser, db: DbSession) -> Overview:
    field, _ = require_role(field_id, user, db, FieldRole.viewer)
    demo_date = get_demo_date(db)
    job, pending = shown_job(db, field, demo_date)
    stale = is_stale(job, demo_date)
    updated_at = job.finished_at

    starts = StageStarts(job)
    current, current_since = starts.current(demo_date)
    upcoming = [
        UpcomingStage(**stage_model(stage).model_dump(), date=date_range(dates))
        for stage, dates in starts.stages
        if stage != current and date_range(dates).median > demo_date
    ]

    series = [daily_series(job.days[run.id]) for run in job.runs]
    soil = job_soil(job)

    def metric(value: FloatRange | None, column: str, rating: Rating | None) -> Metric:
        return Metric(
            updated_at=updated_at,
            stale=stale,
            # None when no run has a value: 0 would look like a real reading,
            # for example bone-dry soil
            value=value,
            unit=UNITS[column],
            rating=rating if value is not None else None,
        )

    lai = range_on(series, demo_date, "lai")
    paw = range_on(series, demo_date, "paw")
    # The value at harvest: the last day of each run
    harvest = [s[-1].grain_yield for s in series if s and s[-1].grain_yield is not None]
    predicted_yield = float_range(harvest) if harvest else None

    overview = Overview(
        as_of=demo_date,
        job_id=job.job_id,
        field=FieldInfo(
            id=field.id,
            name=field.name,
            crop="wheat",
            area_ha=field.area_ha,
            cell_id=field.cell_id,
            sowing=sowing(field, job, demo_date),
        ),
        stage=StageInfo(
            updated_at=updated_at,
            stale=stale,
            current=stage_model(current),
            current_since=current_since,
            upcoming=upcoming,
        ),
        metrics=Metrics(
            lai=metric(lai, "lai", lai_rating(job)),
            paw=metric(paw, "paw", paw_rating(paw, soil)),
            predicted_yield=metric(
                predicted_yield,
                "grain_yield",
                yield_rating(predicted_yield),
            ),
        ),
        weather=weather_on(db, field.cell_id, demo_date),
        alerts=Alerts(
            updated_at=updated_at,
            stale=stale,
            items=field_alerts(job, demo_date, soil),
        ),
        summary=None,
        satellite=satellite_overview(db, field, demo_date, series),
        pending_job=pending,
    )
    # Made from the finished overview, so the summary sees all of its facts
    overview.summary = health_summary(db, overview, updated_at, stale)
    return overview


def lai_rating(job: FinishedJob) -> Rating | None:
    """Rate the LAI at flowering, the median over the runs that reach it.

    The scale (S4-37) is for the LAI at flowering, so the card's rating says
    how big the canopy is expected to be then (or was, after flowering), the
    same way the yield card rates the yield at harvest. None when no run
    reaches flowering.
    """
    values = []
    for run in job.runs:
        rows = job.days[run.id]
        flowering = stage_dates(rows).get(FLOWERING)
        lai = next((r.lai for r in rows if r.date == flowering), None)
        if lai is not None:
            values.append(lai)
    return rate("lai_at_flowering", float_range(values).median) if values else None


def yield_rating(predicted_yield: FloatRange | None) -> Rating | None:
    """Rate the median yield at harvest, in t/ha (the API reports kg/ha)."""
    if predicted_yield is None:
        return None
    return rate("yield_t_ha", predicted_yield.median / 1000)


def paw_rating(paw: FloatRange | None, soil: SoilLimits | None) -> Rating | None:
    """Rate the root zone water as a share of the most it can hold for the plant.

    paw is already the water above LL15, so the share is paw / (DUL - LL15).
    """
    if paw is None or soil is None:
        return None
    return rate("usable_water_pct", paw.median / soil.available_water_mm * 100)


def sowing(field: Field, job: FinishedJob, demo_date: dt.date) -> Sowing:
    """The sowing card: the day APSIM sowed (the median over the runs)."""
    dates = [run.sowing_date for run in job.runs if run.sowing_date is not None]
    date = date_range(dates).median if dates else field.sowing_date
    return Sowing(
        status=(
            SowingStatus.sown
            if date is not None and date <= demo_date
            else SowingStatus.planned
        ),
        date=date,
        window_start=field.sowing_window_start,
        window_end=field.sowing_window_end,
    )


# How far back the weather card looks for a day when the demo date has none
WEATHER_FALLBACK_DAYS = dt.timedelta(days=7)


def weather_on(db: DbSession, cell_id: str | None, date: dt.date) -> Weather | None:
    """The weather card: DMI's stored day for the field's cell.

    When data for `date` is missing, falls back to the latest stored complete
    day in the WEATHER_FALLBACK_DAYS before it, and marks it stale, so the
    card can show the last successful update (NFR-02). Older weather says
    nothing about today, so then there is no card.
    """
    if cell_id is None:
        return None
    row = db.scalar(
        select(WeatherDaily).where(
            WeatherDaily.cell_id == cell_id, WeatherDaily.date == date
        )
    )
    stale = False
    if row is None or None in (row.maxt, row.mint, row.rain):
        row = db.scalar(
            select(WeatherDaily)
            .where(
                WeatherDaily.cell_id == cell_id,
                WeatherDaily.date < date,
                WeatherDaily.date >= date - WEATHER_FALLBACK_DAYS,
                WeatherDaily.maxt.is_not(None),
                WeatherDaily.mint.is_not(None),
                WeatherDaily.rain.is_not(None),
            )
            .order_by(WeatherDaily.date.desc())
            .limit(1)
        )
        if row is None:
            return None
        stale = True
    return Weather(
        updated_at=row.fetched_at,
        stale=stale,
        date=row.date,
        condition=None,
        temp_c=round((row.maxt + row.mint) / 2, 1),
        temp_min_c=row.mint,
        temp_max_c=row.maxt,
        rain_mm=row.rain,
        wind_ms=row.wind_speed,
        humidity_pct=row.rh,
    )


@router.get("/{field_id}/timeline", response_model=Timeline)
def field_timeline(field_id: int, user: CurrentUser, db: DbSession) -> Timeline:
    field, _ = require_role(field_id, user, db, FieldRole.viewer)
    demo_date = get_demo_date(db)
    job, pending = shown_job(db, field, demo_date)

    starts = StageStarts(job)
    current, _ = starts.current(demo_date)

    def stage_status(stage: StageDef, start: dt.date) -> StageStatus:
        if stage == current and start <= demo_date:
            return StageStatus.current
        return StageStatus.past if start <= demo_date else StageStatus.upcoming

    stages = []
    for stage, dates in starts.stages:
        start = date_range(dates)
        every_run_before_d = len(dates) == starts.runs_total and start.max <= demo_date
        stages.append(
            TimelineStage(
                **stage_model(stage).model_dump(),
                note=stage.note,
                status=stage_status(stage, start.median),
                basis=(
                    StageBasis.simulated_observed
                    if every_run_before_d
                    else StageBasis.predicted
                ),
                start=start,
                runs_reached=len(dates),
                runs_total=starts.runs_total,
            )
        )

    return Timeline(
        updated_at=job.finished_at,
        stale=is_stale(job, demo_date),
        as_of=demo_date,
        field_id=field_id,
        stages=stages,
        pending_job=pending,
    )


@router.get("/{field_id}/timeline/details", response_model=TimelineDetails)
def field_timeline_details(
    field_id: int, user: CurrentUser, db: DbSession
) -> TimelineDetails:
    field, _ = require_role(field_id, user, db, FieldRole.viewer)
    demo_date = get_demo_date(db)
    job, _ = shown_job(db, field, demo_date)

    days = timeline_days(job)
    add_weather(db, days, field.cell_id, demo_date)

    return TimelineDetails(
        updated_at=job.finished_at,
        stale=is_stale(job, demo_date),
        as_of=demo_date,
        field_id=field_id,
        units=DETAIL_UNITS,
        days=days,
    )


def add_weather(
    db: DbSession, days: list[TimelineDay], cell_id: str | None, demo_date: dt.date
) -> None:
    """Fill in the DMI mean temperature and rain of each day up to the demo date.

    Days after the demo date, and days that DMI has no row for, keep None.
    """
    if not days or cell_id is None:
        return
    rows = db.scalars(
        select(WeatherDaily).where(
            WeatherDaily.cell_id == cell_id,
            WeatherDaily.date >= days[0].date,
            WeatherDaily.date <= min(days[-1].date, demo_date),
        )
    )
    weather_by_date = {row.date: row for row in rows}
    for day in days:
        weather = weather_by_date.get(day.date)
        if weather is None:
            continue
        if weather.maxt is not None and weather.mint is not None:
            day.temp_c = round((weather.maxt + weather.mint) / 2, 1)
        day.rain_mm = weather.rain
