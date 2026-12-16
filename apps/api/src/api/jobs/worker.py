"""The worker: runs queued simulation jobs with the sim service (S4-31).

A job is all simulation_runs rows with the same job_id, one per weather season
(see api.jobs.queue). The worker takes the oldest queued job, sends all of its
seasons to the sim service in one request, and stores the daily rows. Pages
only read the tables, so they never wait for APSIM.

Run it next to the API, from apps/api:

    uv run python -m api.jobs.worker

Several workers can run at the same time: each one locks the runs it takes
with SELECT ... FOR UPDATE SKIP LOCKED, so no job runs twice.

Temporary problems: when the sim service cannot be reached or says it is busy
(503), or DMI does not answer, nothing is wrong with the job itself. The runs go
back in the queue and wait a little longer each time (see requeue_later), and
fail only after MAX_RETRIES tries. Real errors, such as an APSIM error or a
field without weather, fail the job at once.

Weather: before a job runs, the worker downloads the days the field's cell is
missing (S4-32). It does this here and not in POST /fields, because a new cell
needs about 11 years from DMI, and a DMI outage must not stop a field from being
created.

Ensemble (S5-31): a job has one run per past season. Each member gets the
observed 2025/26 weather up to the job's demo date, then the same days of its
past season (api.weather.ensemble.build_ensemble). All members go to the sim in
one request, and the sim runs them in one APSIM process, one ensemble at a time
(S3-05). A failed member fails only its own run. The job is done when enough
runs worked (api.jobs.status.MIN_DONE_PERCENT).

Older jobs have one run with the season "2025/26". That run gets the stored
weather of the observed season (season_weather), so a job that was queued
before this change still runs.
"""

import datetime as dt
import logging
import os
import random
import time
import uuid
from collections.abc import Callable, Sequence
from typing import Any

import httpx
from geoalchemy2.shape import to_shape
from sqlalchemy import ColumnElement, DateTime, func, insert, or_, select
from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.db.models.simulation import RunStatus, SimulationDaily, SimulationRun
from api.jobs.status import demo_date_of
from api.weather.dmi import NoWeatherData
from api.weather.ensemble import OBSERVED_SEASON, MetRow, build_ensemble
from api.weather.stations import DMI_ERRORS, wind_station_or_none
from api.weather.store import (
    MET_COLUMNS,
    dates_without_values,
    fetch_missing,
    stored_rows,
)

logger = logging.getLogger(__name__)

SIM_URL = os.getenv("SIM_URL", "http://localhost:8001").rstrip("/")
# On Cloud Run the sim service is private (S4-36): only callers with a Google
# ID token for its URL get in. With SIM_ID_TOKEN=true the worker fetches one
# from the metadata server for every request. Leave it unset locally.
SIM_ID_TOKEN = os.getenv("SIM_ID_TOKEN", "").strip().lower() in {"1", "true", "yes"}
METADATA_IDENTITY_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/"
    "service-accounts/default/identity"
)

# The time limits fit inside each other, and test_worker checks the order:
#   the sim's wait for another ensemble + APSIM's limit < SIM_TIMEOUT_SECONDS
#   SIM_TIMEOUT_SECONDS is well below STUCK_AFTER
# The sim waits this long for another ensemble, then answers 503
# (LOCK_WAIT_SECONDS in apps/sim/src/sim/simulate.py)
SIM_LOCK_WAIT_SECONDS = 60
# APSIM stops after this (RUN_TIMEOUT_SECONDS in apps/sim/src/sim/apsim.py)
APSIM_TIMEOUT_SECONDS = 300
# So the worker never gives up on a request that the sim will still run
SIM_TIMEOUT_SECONDS = SIM_LOCK_WAIT_SECONDS + APSIM_TIMEOUT_SECONDS + 30
# How long the worker sleeps when no job is queued
POLL_SECONDS = 2.0
# A run that is still running after this was taken by a worker that stopped
STUCK_AFTER = dt.timedelta(minutes=15)
# A stuck run is queued again once. The second time it fails.
MAX_ATTEMPTS = 2

# A job that keeps hitting a temporary problem fails after this many retries
MAX_RETRIES = 5
# The wait before each retry doubles: 15, 30, 60, 120, 120 s, about 6 minutes
# in all. That covers a restart of the sim container or a short DMI outage.
RETRY_FIRST_WAIT_SECONDS = 15
RETRY_MAX_WAIT_SECONDS = 120
# HTTP answers that mean "not now" rather than "this request is wrong"
TEMPORARY_STATUSES = {429, 502, 503}
# How many of the oldest queued jobs a worker tries before it gives up
CANDIDATE_JOBS = 10
# The last day of weather a job needs: the end of the replayed 2025/26 season.
# fetch_missing loads everything from HISTORY_START, so the past seasons of the
# ensemble are loaded too.
WEATHER_UNTIL = dt.date(2026, 8, 31)
# Errors are stored in the run, so keep them short enough to read on a page
MAX_ERROR_LENGTH = 1000

# The response columns that simulation_daily stores, in the sim's names
DAILY_COLUMNS = (
    "stage",
    "zadoks",
    "lai",
    "biomass",
    "biomass_n",
    "grain_yield",
    "grain_protein",
    "grain_size",
    "grain_number",
    "grain_wt",
    "grain_n",
    "sw",
    "paw",
    "stems",
)

# Takes the request body of POST /sim/simulate and returns the response body.
# Tests pass a fake, so they never need the sim service.
SimClient = Callable[[dict[str, Any]], dict[str, Any]]


class JobError(Exception):
    """The job cannot run. Every run of the job fails with this message."""


class TemporaryJobError(Exception):
    """The job cannot run right now, but nothing is wrong with it.

    For example the sim service is restarting or busy, or DMI does not answer.
    The runs go back in the queue (see requeue_later). retry_after is the wait
    that the other service asked for, in seconds, if it said one.
    """

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def sim_auth_headers() -> dict[str, str]:
    """Return the Authorization header for the sim service, or none locally.

    The metadata server of Cloud Run signs an ID token for the worker's service
    account, with the sim's URL as the audience. A token lasts an hour, and
    asking for one is fast, so the worker asks for each request.
    """
    if not SIM_ID_TOKEN:
        return {}
    try:
        response = httpx.get(
            METADATA_IDENTITY_URL,
            params={"audience": SIM_URL},
            headers={"Metadata-Flavor": "Google"},
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        # The details (metadata URL, sim URL) go to the log, not to the job's
        # error, which the field pages show to users
        logger.warning("No ID token for the sim service: %s", error)
        # Temporary: the metadata server runs next to the instance and answers
        # again after a moment, so the job is queued again (see requeue_later)
        raise TemporaryJobError(
            "The worker could not sign in to the sim service."
        ) from error
    return {"Authorization": f"Bearer {response.text.strip()}"}


def http_sim_client(body: dict[str, Any]) -> dict[str, Any]:
    """Call POST /sim/simulate of the sim service.

    Raises TemporaryJobError when the sim is not reachable or busy: then APSIM
    did not run, so trying again later is safe. Raises JobError for everything
    else, including a read timeout: then APSIM may have hung, and running the
    same request again would most likely hang again.
    """
    headers = sim_auth_headers()
    try:
        response = httpx.post(
            f"{SIM_URL}/sim/simulate",
            json=body,
            headers=headers,
            timeout=SIM_TIMEOUT_SECONDS,
        )
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        # Not started yet, or restarting (docker compose up, --reload)
        raise TemporaryJobError(
            f"The sim service could not be reached: {error}"
        ) from error
    except httpx.RemoteProtocolError as error:
        # The sim closed the connection without an answer, for example because
        # it restarted during the request. No results came back, so run it again.
        raise TemporaryJobError(
            f"The sim service closed the connection: {error}"
        ) from error
    except httpx.HTTPError as error:
        raise JobError(f"The sim service did not answer: {error}") from error
    if response.status_code in TEMPORARY_STATUSES:
        raise TemporaryJobError(
            f"The sim service answered {response.status_code}: {response.text[:200]}",
            retry_after_seconds(response),
        )
    if response.status_code != 200:
        raise JobError(
            f"The sim service answered {response.status_code}: {response.text[:500]}"
        )
    return response.json()


def retry_after_seconds(response: httpx.Response) -> float | None:
    """Return the Retry-After header in seconds, or None when it has none.

    The header can also be a date. The sim only sends seconds, so a date counts
    as no header, and the worker's own wait applies.
    """
    try:
        return max(0.0, float(response.headers["Retry-After"]))
    except (KeyError, ValueError):
        return None


# Taking a job


def requeue_stuck_runs(db: Session, now: dt.datetime | None = None) -> int:
    """Queue stuck runs again, or fail them after MAX_ATTEMPTS. Returns how many.

    A run is stuck when it is still running STUCK_AFTER after a worker took it,
    for example because the worker container stopped. Does not commit.

    It takes the same job lock as take_job (see try_lock_job), so it changes
    all stuck runs of a job together, and never a job that a worker is taking
    at the same moment.
    """
    now = now or dt.datetime.now(dt.UTC)
    candidate_jobs = db.scalars(
        select(SimulationRun.job_id)
        .where(
            SimulationRun.status == RunStatus.running,
            SimulationRun.started_at < now - STUCK_AFTER,
        )
        .distinct()
    ).all()
    total = 0
    for job_id in candidate_jobs:
        if not try_lock_job(db, job_id):
            continue  # a worker is taking this job right now
        stuck = db.scalars(
            select(SimulationRun)
            .where(
                SimulationRun.job_id == job_id,
                SimulationRun.status == RunStatus.running,
                SimulationRun.started_at < now - STUCK_AFTER,
            )
            .with_for_update()
        ).all()
        for run in stuck:
            # attempts also counts the takes after a temporary problem; those were
            # not stuck, so leave them out
            if run.attempts - run.retries < MAX_ATTEMPTS:
                run.status = RunStatus.queued
                run.started_at = None
            else:
                run.status = RunStatus.failed
                run.error = (
                    f"The run was still running after {STUCK_AFTER} twice, "
                    "so it was stopped."
                )
                run.finished_at = now
        total += len(stuck)
    if total:
        logger.warning("Found %d stuck runs", total)
    return total


def take_job(db: Session) -> list[SimulationRun]:
    """Take the oldest queued job: set its queued runs to running and return them.

    Returns an empty list when no job is queued. A job that waits after a
    temporary problem (retry_at in the future) is skipped until its time. Does
    not commit: commit right away, so other workers see the runs as running.

    Row locks alone could split a job: when one worker has locked the first run
    of a job, SKIP LOCKED lets a second worker take the other runs. So a worker
    first takes a lock on the whole job (a Postgres advisory lock, which ends
    with the transaction) and skips jobs that another worker holds.
    """
    candidates = db.scalars(
        select(SimulationRun.job_id)
        .where(SimulationRun.status == RunStatus.queued, ready_to_run())
        .group_by(SimulationRun.job_id)
        .order_by(func.min(SimulationRun.created_at), func.min(SimulationRun.id))
        .limit(CANDIDATE_JOBS)
    ).all()
    for job_id in candidates:
        if not try_lock_job(db, job_id):
            continue  # another worker is taking this job
        runs = db.scalars(
            select(SimulationRun)
            .where(
                SimulationRun.job_id == job_id,
                # All of them, also one whose retry time is a moment later
                SimulationRun.status == RunStatus.queued,
            )
            .order_by(SimulationRun.id)
            .with_for_update()
        ).all()
        if not runs:
            continue  # another worker took it before this worker got the lock
        for run in runs:
            run.status = RunStatus.running
            run.started_at = func.now()
            run.attempts += 1
            run.retry_at = None
            run.error = None
        db.flush()
        return list(runs)
    return []


def ready_to_run() -> ColumnElement[bool]:
    """The condition for a queued run that does not wait for a retry."""
    return or_(SimulationRun.retry_at.is_(None), SimulationRun.retry_at <= func.now())


def try_lock_job(db: Session, job_id: uuid.UUID) -> bool:
    """Take the advisory lock of a job, if no other worker holds it.

    The lock ends with the transaction. Returns False when another worker
    holds it.
    """
    return bool(db.scalar(select(func.pg_try_advisory_xact_lock(job_lock_key(job_id)))))


def job_lock_key(job_id: uuid.UUID) -> int:
    """Return the advisory lock key of a job: the first 8 bytes of its id."""
    return int.from_bytes(job_id.bytes[:8], "big", signed=True)


# Running a job


def run_job(
    db: Session,
    runs: Sequence[SimulationRun],
    sim: SimClient,
    taken: dict[int, int] | None = None,
) -> None:
    """Run the taken runs of one job and store the results. Does not commit.

    A failed member fails only its own run. When the whole job cannot run (no
    field, missing weather), every run fails with the same message. When the
    sim service is down or busy for a moment, the runs go back in the queue.

    `taken` is the attempts value of each run when this worker took it. Results
    are only written for runs that this worker still owns (see owned_runs).
    """
    taken = taken if taken is not None else {run.id: run.attempts for run in runs}
    try:
        body = simulate_request(db, runs)
        response = sim(body)
    except TemporaryJobError as error:
        requeue_later(owned_runs(db, taken), error)
        return
    except JobError as error:
        fail_runs(owned_runs(db, taken), str(error))
        return

    results = {member["season"]: member for member in response["members"]}
    for run in owned_runs(db, taken):
        result = results.get(run.season)
        if result is None:
            fail_runs([run], "The sim service returned no result for this season.")
        elif result["status"] != "ok":
            fail_runs([run], result["error"] or "The sim service gave no reason.")
        else:
            store_result(db, run, result)


def owned_runs(db: Session, taken: dict[int, int]) -> list[SimulationRun]:
    """Lock and return the runs that this worker still owns.

    A run is no longer this worker's when another worker took it after it
    counted as stuck (its attempts changed), or when it is gone because the
    field was deleted. Those runs are left alone. The lock lasts until the
    commit, so the run cannot change or be deleted while the results are written.
    """
    runs = db.scalars(
        select(SimulationRun)
        .where(
            SimulationRun.id.in_(taken),
            SimulationRun.status == RunStatus.running,
        )
        .order_by(SimulationRun.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    owned = [run for run in runs if run.attempts == taken[run.id]]
    if len(owned) < len(taken):
        logger.warning(
            "%d of %d runs were taken over or deleted, so their results are dropped",
            len(taken) - len(owned),
            len(taken),
        )
    return owned


def simulate_request(db: Session, runs: Sequence[SimulationRun]) -> dict[str, Any]:
    """Build the POST /sim/simulate body for the runs of one job."""
    field = db.get(Field, runs[0].field_id)
    if field is None:
        raise JobError("The field of this job no longer exists.")
    if field.cell_id is None:
        raise JobError("The field has no DMI weather cell.")

    inputs = runs[0].inputs or {}
    point = to_shape(field.geom).representative_point()
    body: dict[str, Any] = {
        "latitude": round(point.y, 6),
        "longitude": round(point.x, 6),
        # The soil the job was queued with, not the field's current soil, so
        # the ratings and alerts (api.crop.soils) read the soil the sim used.
        # A job queued without one gets the sim's default soil.
        "soil_profile": inputs.get("soil_profile"),
        "events": inputs.get("events", []),
        "members": members(db, field.cell_id, runs),
    }
    body.update(sowing(inputs, field))
    return body


def members(
    db: Session, cell_id: str, runs: Sequence[SimulationRun]
) -> list[dict[str, Any]]:
    """Return the members of the sim request: the weather of each run's season.

    A past season gets the ensemble weather for the job's demo date. The
    observed season (older one-run jobs) gets its stored weather.
    """
    weather: dict[str, list[dict[str, Any]]] = {}
    past = [run.season for run in runs if run.season != OBSERVED_SEASON]
    if past:
        weather.update(ensemble_weather(db, cell_id, demo_date_of(runs), past))
    for run in runs:
        if run.season == OBSERVED_SEASON:
            weather[run.season] = season_weather(db, cell_id, run.season)
    return [{"season": run.season, "met": weather[run.season]} for run in runs]


def ensemble_weather(
    db: Session, cell_id: str, demo_date: dt.date | None, seasons: Sequence[str]
) -> dict[str, list[dict[str, Any]]]:
    """Return the sim's weather rows of each member, by past season.

    Raises JobError when the job has no demo date, when build_ensemble refuses
    the demo date or a season, and when no weather is stored at all. A gap in
    one member is left to the sim: it fills a single day and fails only that
    member for a longer gap.
    """
    if demo_date is None:
        raise JobError("The job has no demo date, so it has no ensemble weather.")
    try:
        ensemble = build_ensemble(db, cell_id, demo_date, seasons)
    except ValueError as error:
        raise JobError(f"Could not build the ensemble weather: {error}") from error
    if not any(has_values(row) for rows in ensemble.values() for row in rows):
        raise JobError(
            f"No weather is stored for {cell_id} for the {OBSERVED_SEASON} season "
            "or the past seasons. Load it with api.weather.store.fetch_missing."
        )
    return {
        season: [
            {"date": row["date"].isoformat(), **{c: row[c] for c in MET_COLUMNS}}
            for row in rows
        ]
        for season, rows in ensemble.items()
    }


def has_values(row: MetRow) -> bool:
    return any(row[column] is not None for column in MET_COLUMNS)


def load_job_weather(
    db: Session, runs: Sequence[SimulationRun], taken: dict[int, int]
) -> bool:
    """Load the weather of the job's field in its own short transaction.

    Commits the weather, so no weather or field row stays locked while APSIM
    runs, and a later error does not throw the download away. Then it renews
    started_at, so a long DMI download does not make the job count as stuck.

    Returns False when the weather could not be loaded. Then the runs are
    failed, or queued again when DMI is down for a moment, and committed, and
    the job must not run now.
    """
    field = db.get(Field, runs[0].field_id)
    if field is None or field.cell_id is None:
        return True  # simulate_request fails the job with the reason
    try:
        load_weather(db, field)
        db.commit()
    except TemporaryJobError as error:
        db.rollback()
        requeue_later(owned_runs(db, taken), error)
        db.commit()
        return False
    except JobError as error:
        db.rollback()
        fail_runs(owned_runs(db, taken), str(error))
        db.commit()
        return False

    # clock_timestamp, not now(): now() is the start of the transaction
    for run in owned_runs(db, taken):
        run.started_at = func.clock_timestamp()
    db.commit()
    return True


def load_weather(db: Session, field: Field) -> None:
    """Download the days the field's cell is missing, up to WEATHER_UNTIL.

    Does nothing when every day is stored. Needs the field's min wind station,
    and looks it up when field creation could not reach DMI.
    """
    if field.wind_station_id is None:
        station = wind_station_or_none(to_shape(field.geom))
        if station is None:
            raise TemporaryJobError(
                "The field has no DMI wind station, because DMI did not answer."
            )
        field.wind_station_id = station
        # Keep the station even if the download fails, and do not hold the
        # field row locked while DMI downloads
        db.commit()
    try:
        saved = fetch_missing(db, field.cell_id, field.wind_station_id, WEATHER_UNTIL)
    except DMI_ERRORS as error:
        # The DMI client already retried for a few seconds, so this outage is
        # longer. Try again in a while.
        raise TemporaryJobError(
            f"Could not load the weather from DMI: {error}"
        ) from error
    except NoWeatherData as error:
        # DMI answered, but has no values for this cell: trying again won't help
        raise JobError(f"Could not load the weather from DMI: {error}") from error
    if saved:
        logger.info("Loaded %d days of weather for %s", saved, field.cell_id)


def sowing(inputs: dict[str, Any], field: Field) -> dict[str, Any]:
    """Return the sowing date or window of the job.

    The job inputs win, because they are what the job was queued with. A job
    without them uses the field's current values.
    """
    if inputs.get("sowing_date"):
        return {"sowing_date": inputs["sowing_date"]}
    if inputs.get("sowing_window"):
        return {"sowing_window": inputs["sowing_window"]}
    if field.sowing_date is not None:
        return {"sowing_date": field.sowing_date.isoformat()}
    return {
        "sowing_window": {
            "start": field.sowing_window_start.isoformat(),
            "end": field.sowing_window_end.isoformat(),
        }
    }


def season_dates(season: str) -> tuple[dt.date, dt.date]:
    """Return the first and last day of a season, for example "2025/26"."""
    try:
        first_year = int(season.split("/")[0])
    except ValueError as error:
        raise JobError(f"Not a season: {season!r}") from error
    return dt.date(first_year, 9, 1), dt.date(first_year + 1, 8, 31)


def season_weather(db: Session, cell_id: str, season: str) -> list[dict[str, Any]]:
    """Return the stored weather of one season as the sim's weather rows.

    A single missing day is sent as None, and the sim fills it. Raises JobError
    when the season has no stored weather at all, for example a season that
    DMI has no data for yet.
    """
    start, end = season_dates(season)
    rows = stored_rows(db, cell_id, start, end)
    missing = dates_without_values(rows, MET_COLUMNS, start, end)
    if len(missing) == (end - start).days + 1:
        raise JobError(
            f"No weather is stored for {cell_id} from {start} to {end}. "
            "Load it with api.weather.store.fetch_missing."
        )
    return [
        {"date": row.date.isoformat(), **{c: getattr(row, c) for c in MET_COLUMNS}}
        for row in rows
    ]


def store_result(db: Session, run: SimulationRun, result: dict[str, Any]) -> None:
    """Store the daily rows of one member and mark its run done."""
    if not result.get("daily"):
        fail_runs([run], "Simulation produced no daily results.")
        return
    db.execute(
        insert(SimulationDaily),
        [
            {
                "run_id": run.id,
                "date": dt.date.fromisoformat(day["date"]),
                # .get: a sim without the stem count (before PR #50) sends no stems
                **{column: day.get(column) for column in DAILY_COLUMNS},
            }
            for day in result["daily"]
        ],
    )
    run.status = RunStatus.done
    run.sowing_date = dt.date.fromisoformat(result["sowing_date"])
    run.runtime_ms = result["runtime_ms"]
    run.error = None
    run.finished_at = func.clock_timestamp()


def fail_runs(runs: Sequence[SimulationRun], message: str) -> None:
    for run in runs:
        run.status = RunStatus.failed
        run.error = message[:MAX_ERROR_LENGTH]
        run.finished_at = func.clock_timestamp()


def requeue_later(runs: Sequence[SimulationRun], error: TemporaryJobError) -> None:
    """Put the runs of a job back in the queue after a temporary problem.

    They wait before the next try (see retry_wait_seconds), so the worker does
    not hammer a service that is down and runs other jobs in the meantime.
    After MAX_RETRIES retries the runs fail with the reason. All runs of a job
    get the same retry time, so the job is taken again as a whole.
    """
    if not runs:
        return
    retries = max(run.retries for run in runs)
    if retries >= MAX_RETRIES:
        fail_runs(
            runs,
            f"{str(error).rstrip('.')}. Tried {MAX_RETRIES + 1} times, so the "
            "job stopped. Start it again later.",
        )
        return
    wait = retry_wait_seconds(retries, error.retry_after)
    logger.warning("Trying the job again in %.0f s: %s", wait, error)
    for run in runs:
        run.status = RunStatus.queued
        run.started_at = None
        run.retries = retries + 1
        # The database clock, the same one that take_job compares with
        run.retry_at = func.clock_timestamp(
            type_=DateTime(timezone=True)
        ) + dt.timedelta(seconds=wait)


def retry_wait_seconds(retries: int, retry_after: float | None) -> float:
    """How long to wait before the next try, after `retries` earlier retries.

    The wait doubles each time, up to RETRY_MAX_WAIT_SECONDS, with up to 20%
    random spread so that jobs which failed together do not all come back in
    the same second. It is never shorter than what the other service asked for
    (Retry-After), but that wish is capped too.
    """
    backoff = min(RETRY_FIRST_WAIT_SECONDS * 2**retries, RETRY_MAX_WAIT_SECONDS)
    backoff *= random.uniform(0.8, 1.2)
    asked = min(retry_after or 0.0, RETRY_MAX_WAIT_SECONDS)
    return max(backoff, asked)


# The loop


def work_once(db: Session, sim: SimClient = http_sim_client) -> uuid.UUID | None:
    """Run the oldest queued job, if there is one, and return its job_id.

    Commits after taking the job, so other workers skip it, after loading the
    weather (see load_job_weather), and with the results or the retry. No row
    is locked while DMI or APSIM runs.
    """
    requeue_stuck_runs(db)
    runs = take_job(db)
    db.commit()
    if not runs:
        return None

    job_id = runs[0].job_id
    # Plain values, so they still work if the rows are deleted during the job
    taken = {run.id: run.attempts for run in runs}
    logger.info("Running job %s with %d runs", job_id, len(runs))
    started = time.perf_counter()
    try:
        if load_job_weather(db, runs, taken):
            run_job(db, runs, sim, taken)
        db.commit()
    except Exception:
        # Anything unexpected fails the job instead of leaving it running until
        # it counts as stuck
        logger.exception("Job %s failed", job_id)
        db.rollback()
        try:
            message = "The simulation worker hit an unexpected error. Try again later."
            fail_runs(owned_runs(db, taken), message)
            db.commit()
        except Exception:
            # The database itself has a problem. The runs stay running and
            # count as stuck later.
            logger.exception("Could not mark job %s as failed", job_id)
            db.rollback()
    logger.info("Job %s finished in %.1f s", job_id, time.perf_counter() - started)
    return job_id


def work_safely(
    session_factory: Callable[[], Session], sim: SimClient = http_sim_client
) -> uuid.UUID | None:
    """Run work_once in a new session. Any error is logged, never raised.

    The worker must keep running when the database is briefly down or a job
    fails in a way nobody foresaw, otherwise every later job stays queued.
    """
    try:
        with session_factory() as db:
            return work_once(db, sim)
    except Exception:
        logger.exception("The worker loop failed, trying again")
        return None


RETENTION_INTERVAL_SECONDS = 60 * 60


def run_retention_safely(session_factory: Callable[[], Session]) -> None:
    """Run GDPR retention cleanup in a fresh session. Errors are logged, never raised."""
    from api.retention import purge_expired_data

    try:
        with session_factory() as db:
            purge_expired_data(db)
    except Exception:
        logger.exception("Retention cleanup failed")


def main() -> None:
    from api.db.session import session_local

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    from api.summary import llm
    from api.summary.worker import work_summary_safely

    logger.info("Worker started, sim service at %s", SIM_URL)
    if llm.enabled() and llm.LLM_URL:
        logger.info("Health summaries by %s at %s", llm.LLM_MODEL, llm.LLM_URL)
    last_retention = 0.0
    while True:
        now = time.monotonic()
        if now - last_retention >= RETENTION_INTERVAL_SECONDS:
            run_retention_safely(session_local)
            last_retention = now
        # A summary takes seconds and a job minutes, so a summary goes first
        summary = work_summary_safely(session_local)
        if work_safely(session_local) is None and summary is None:
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
