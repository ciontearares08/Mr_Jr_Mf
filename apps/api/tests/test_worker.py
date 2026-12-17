"""Tests for the simulation worker. They need the Postgres database, not the sim.

The sim service is replaced by a fake client that records the request and
returns a canned response.
"""

import datetime as dt
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from geoalchemy2 import WKTElement
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.db.models.simulation import RunStatus, SimulationDaily, SimulationRun
from api.db.models.weather_daily import WeatherDaily
from api.jobs import worker
from api.jobs.queue import queue_job
from api.jobs.status import job_error, job_status
from api.schemas.job import JobStatus
from api.weather.dmi import NoWeatherData
from api.weather.ensemble import ENSEMBLE_SEASONS

CELL = "10km_test_1"
SEASON = "2025/26"
INPUTS = {"demo_date": dt.date(2026, 3, 15), "sowing_date": dt.date(2025, 10, 1)}
# Two past seasons of the ensemble, enough to tell the members apart
PAST = ["2023/24", "2024/25"]


@pytest.fixture(autouse=True)
def no_other_jobs(db: Session) -> None:
    """Fail the queued and running runs already in the database.

    The test database is the dev database, so it can hold real jobs. The change
    is rolled back with the rest of the test.
    """
    db.execute(
        update(SimulationRun)
        .where(SimulationRun.status.in_([RunStatus.queued, RunStatus.running]))
        .values(status=RunStatus.failed, error="Failed by the test setup")
    )


@pytest.fixture(autouse=True)
def no_dmi(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Never call DMI. Returns the fetch_missing calls the worker made."""
    calls: list[tuple] = []

    def fake_fetch_missing(db, cell_id, wind_station_id, until):
        calls.append((cell_id, wind_station_id, until))
        return 0

    monkeypatch.setattr(worker, "fetch_missing", fake_fetch_missing)
    monkeypatch.setattr(worker, "wind_station_or_none", lambda geometry: "06180")
    return calls


@pytest.fixture
def field(db: Session) -> Field:
    field = Field(
        name="Worker test field",
        geom=WKTElement(
            "POLYGON((12.50 55.60, 12.52 55.60, 12.52 55.61, 12.50 55.60))",
            srid=4326,
        ),
        area_ha=1.0,
        cell_id=CELL,
        sowing_date=dt.date(2025, 9, 20),
    )
    db.add(field)
    db.flush()
    return field


def add_season_weather(db: Session, first_year: int = 2025, rain: float = 1.0) -> None:
    start = dt.date(first_year, 9, 1)
    db.add_all(
        WeatherDaily(
            cell_id=CELL,
            date=start + dt.timedelta(days=i),
            radn=10.0,
            maxt=12.0,
            mint=4.0,
            rain=rain,
        )
        for i in range(365)
    )
    db.flush()


class FakeSim:
    """Records each request and answers with one ok member per season."""

    def __init__(self, failed_seasons: dict[str, str] | None = None) -> None:
        self.requests: list[dict[str, Any]] = []
        self.failed_seasons = failed_seasons or {}

    def __call__(self, body: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(body)
        return {"members": [self.member(m["season"]) for m in body["members"]]}

    def member(self, season: str) -> dict[str, Any]:
        if season in self.failed_seasons:
            return {
                "season": season,
                "status": "failed",
                "runtime_ms": 0,
                "error": self.failed_seasons[season],
                "sowing_date": None,
                "daily": [],
            }
        return {
            "season": season,
            "status": "ok",
            "runtime_ms": 2500,
            "error": None,
            "sowing_date": "2025-10-01",
            "daily": [
                daily_row(dt.date(2025, 10, 1) + dt.timedelta(days=i)) for i in range(3)
            ],
        }


def daily_row(date: dt.date) -> dict[str, Any]:
    return {
        "date": date.isoformat(),
        "stage": "Sowing" if date == dt.date(2025, 10, 1) else None,
        "zadoks": 0.0,
        "lai": 0.1,
        "biomass": 1.0,
        "biomass_n": 0.01,
        "grain_yield": 0.0,
        "grain_protein": None,
        "grain_size": None,
        "grain_number": 0.0,
        "grain_wt": 0.0,
        "grain_n": 0.0,
        "sw": [0.3] * 7,
        "paw": [10.0, None, 10.0, 10.0, 10.0, 10.0, 10.0],
        "stems": 300.0,
    }


def runs_of(db: Session, field: Field) -> list[SimulationRun]:
    return list(
        db.scalars(
            select(SimulationRun)
            .where(SimulationRun.field_id == field.id)
            .order_by(SimulationRun.id)
        )
    )


def test_no_queued_job_does_nothing(db: Session) -> None:
    sim = FakeSim()

    assert worker.work_once(db, sim) is None
    assert sim.requests == []


def test_a_queued_job_runs_and_stores_the_daily_rows(db: Session, field: Field) -> None:
    add_season_weather(db)
    job_id = queue_job(db, field.id, [SEASON], INPUTS)
    sim = FakeSim()

    assert worker.work_once(db, sim) == job_id

    # One request with the job's sowing date (not the field's) and the weather
    [request] = sim.requests
    assert request["sowing_date"] == "2025-10-01"
    assert "sowing_window" not in request
    assert 55.60 <= request["latitude"] <= 55.61
    assert 12.50 <= request["longitude"] <= 12.52
    [member] = request["members"]
    assert member["season"] == SEASON
    assert len(member["met"]) == 365
    assert member["met"][0] == {
        "date": "2025-09-01",
        "radn": 10.0,
        "maxt": 12.0,
        "mint": 4.0,
        "rain": 1.0,
    }

    [run] = runs_of(db, field)
    assert run.status == RunStatus.done
    assert run.sowing_date == dt.date(2025, 10, 1)
    assert run.runtime_ms == 2500
    assert run.attempts == 1
    assert run.error is None
    assert run.started_at is not None
    assert run.finished_at is not None

    daily = db.scalars(
        select(SimulationDaily)
        .where(SimulationDaily.run_id == run.id)
        .order_by(SimulationDaily.date)
    ).all()
    assert [day.date for day in daily] == [
        dt.date(2025, 10, 1),
        dt.date(2025, 10, 2),
        dt.date(2025, 10, 3),
    ]
    assert daily[0].stage == "Sowing"
    assert daily[0].paw == [10.0, None, 10.0, 10.0, 10.0, 10.0, 10.0]
    assert daily[0].stems == 300.0


def test_a_job_without_sowing_inputs_uses_the_field(db: Session, field: Field) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], {"demo_date": dt.date(2026, 3, 15)})
    sim = FakeSim()

    worker.work_once(db, sim)

    assert sim.requests[0]["sowing_date"] == "2025-09-20"


def test_the_sim_gets_the_soil_the_job_was_queued_with(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], {**INPUTS, "soil_profile": "Jyndevad"})
    # The soil changes after the job is queued and before it runs
    field.soil_profile = "Flakkebjerg"
    db.flush()
    sim = FakeSim()

    worker.work_once(db, sim)

    assert sim.requests[0]["soil_profile"] == "Jyndevad"


def test_a_job_queued_without_a_soil_gets_the_sim_default(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)
    field.soil_profile = "Jyndevad"
    db.flush()
    sim = FakeSim()

    worker.work_once(db, sim)

    assert sim.requests[0]["soil_profile"] is None


def test_a_sim_error_fails_every_run_of_the_job(
    db: Session, field: Field, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)

    def sim_is_down(body: dict[str, Any]) -> dict[str, Any]:
        raise worker.JobError("The sim service did not answer: connection refused")

    worker.work_once(db, sim_is_down)

    [run] = runs_of(db, field)
    assert run.status == RunStatus.failed
    assert run.error == "The sim service did not answer: connection refused"
    assert run.finished_at is not None


def test_an_unexpected_error_fails_the_job_instead_of_leaving_it_running(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)

    def broken_sim(body: dict[str, Any]) -> dict[str, Any]:
        return {"not members": []}

    worker.work_once(db, broken_sim)

    [run] = runs_of(db, field)
    assert run.status == RunStatus.failed
    assert (
        run.error == "The simulation worker hit an unexpected error. Try again later."
    )
    assert "KeyError" not in run.error


def test_empty_daily_rows_fails_the_run(db: Session, field: Field) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)

    def empty_daily_sim(body: dict[str, Any]) -> dict[str, Any]:
        return {
            "members": [
                {
                    "season": SEASON,
                    "status": "ok",
                    "sowing_date": "2025-10-01",
                    "runtime_ms": 10,
                    "daily": [],
                }
            ]
        }

    worker.work_once(db, empty_daily_sim)

    [run] = runs_of(db, field)
    assert run.status == RunStatus.failed
    assert "no daily results" in (run.error or "").lower()


def test_a_failed_member_fails_only_its_own_run(db: Session, field: Field) -> None:
    add_season_weather(db, 2024)
    add_season_weather(db, 2025)
    queue_job(db, field.id, ["2024/25", SEASON], INPUTS)
    sim = FakeSim(failed_seasons={"2024/25": "WeatherGapError: 3 days missing"})

    worker.work_once(db, sim)

    # Both seasons went to the sim in one request
    [request] = sim.requests
    assert [member["season"] for member in request["members"]] == ["2024/25", SEASON]
    failed, good = runs_of(db, field)
    assert failed.status == RunStatus.failed
    assert failed.error == "WeatherGapError: 3 days missing"
    assert good.status == RunStatus.done


def test_a_job_without_stored_weather_fails_with_a_clear_message(
    db: Session, field: Field
) -> None:
    queue_job(db, field.id, [SEASON], INPUTS)
    sim = FakeSim()

    worker.work_once(db, sim)

    [run] = runs_of(db, field)
    assert run.status == RunStatus.failed
    assert "No weather is stored for 10km_test_1" in run.error
    assert sim.requests == []


def test_an_ensemble_job_sends_the_observed_weather_then_each_past_season(
    db: Session, field: Field
) -> None:
    # The rain tells the seasons apart: 1 mm observed, 23 and 24 mm in the past
    add_season_weather(db, 2023, rain=23.0)
    add_season_weather(db, 2024, rain=24.0)
    add_season_weather(db, 2025)
    queue_job(db, field.id, PAST, INPUTS)
    sim = FakeSim()

    worker.work_once(db, sim)

    [request] = sim.requests
    members = {member["season"]: member["met"] for member in request["members"]}
    assert list(members) == PAST
    for season, past_rain in (("2023/24", 23.0), ("2024/25", 24.0)):
        met = members[season]
        # Every member covers the observed season and runs on to 31 October,
        # whatever its past season
        assert len(met) == 365 + 61
        assert (met[0]["date"], met[-1]["date"]) == ("2025-09-01", "2026-10-31")
        rain = {row["date"]: row["rain"] for row in met}
        # Observed up to and including the demo date, the past season after it
        assert rain["2026-03-15"] == 1.0
        assert rain["2026-03-16"] == past_rain
    assert {run.status for run in runs_of(db, field)} == {RunStatus.done}


@pytest.mark.parametrize(
    ("n_failed", "status"),
    [(0, JobStatus.done), (2, JobStatus.done), (3, JobStatus.failed)],
)
def test_an_ensemble_job_is_done_when_80_percent_of_its_runs_work(
    db: Session, field: Field, n_failed: int, status: JobStatus
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, ENSEMBLE_SEASONS, INPUTS)
    failed = {
        season: "WeatherGapError: 30 days missing"
        for season in ENSEMBLE_SEASONS[:n_failed]
    }

    worker.work_once(db, FakeSim(failed_seasons=failed))

    runs = runs_of(db, field)
    assert len(runs) == 10
    assert sum(run.status == RunStatus.done for run in runs) == 10 - n_failed
    assert job_status(runs) == status
    # A done job has no error, even with a few failed runs
    if status == JobStatus.done:
        assert job_error(runs) is None
    else:
        assert job_error(runs) == "WeatherGapError: 30 days missing"


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        (
            {"sowing_date": dt.date(2025, 10, 1)},
            "The job has no demo date, so it has no ensemble weather.",
        ),
        (
            {**INPUTS, "demo_date": dt.date(2026, 9, 15)},
            (
                "Could not build the ensemble weather: The demo date 2026-09-15 "
                "is not in the 2025/26 season"
            ),
        ),
    ],
    ids=["no demo date", "demo date after the season"],
)
def test_an_ensemble_job_without_usable_demo_date_fails_with_the_reason(
    db: Session, field: Field, inputs: dict[str, Any], message: str
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, PAST, inputs)
    sim = FakeSim()

    worker.work_once(db, sim)

    runs = runs_of(db, field)
    assert {run.status for run in runs} == {RunStatus.failed}
    assert runs[0].error.startswith(message)
    assert sim.requests == []


def test_an_ensemble_job_without_any_weather_fails_with_a_clear_message(
    db: Session, field: Field
) -> None:
    queue_job(db, field.id, PAST, INPUTS)
    sim = FakeSim()

    worker.work_once(db, sim)

    runs = runs_of(db, field)
    assert {run.status for run in runs} == {RunStatus.failed}
    assert "No weather is stored for 10km_test_1" in runs[0].error
    assert sim.requests == []


def test_the_oldest_job_runs_first(db: Session, field: Field) -> None:
    add_season_weather(db)
    first = queue_job(db, field.id, [SEASON], INPUTS)
    second = queue_job(db, field.id, [SEASON], {**INPUTS, "demo_date": "2026-04-01"})

    assert worker.work_once(db, FakeSim()) == first
    assert worker.work_once(db, FakeSim()) == second
    assert worker.work_once(db, FakeSim()) is None


@pytest.mark.parametrize(
    ("attempts", "status"),
    [
        pytest.param(1, RunStatus.queued, id="first time: queued again"),
        pytest.param(2, RunStatus.failed, id="second time: failed"),
    ],
)
def test_a_stuck_run_is_queued_again_once(
    db: Session, field: Field, attempts: int, status: RunStatus
) -> None:
    queue_job(db, field.id, [SEASON], INPUTS)
    [run] = runs_of(db, field)
    now = dt.datetime.now(dt.UTC)
    run.status = RunStatus.running
    run.attempts = attempts
    run.started_at = now - dt.timedelta(minutes=16)
    db.flush()

    assert worker.requeue_stuck_runs(db, now) == 1

    assert run.status == status
    if status == RunStatus.failed:
        assert "twice" in run.error


def test_a_run_that_is_not_stuck_yet_is_left_alone(db: Session, field: Field) -> None:
    queue_job(db, field.id, [SEASON], INPUTS)
    [run] = runs_of(db, field)
    now = dt.datetime.now(dt.UTC)
    run.status = RunStatus.running
    run.attempts = 1
    run.started_at = now - dt.timedelta(minutes=14)
    db.flush()

    assert worker.requeue_stuck_runs(db, now) == 0
    assert run.status == RunStatus.running


def test_a_job_another_worker_holds_is_skipped(db: Session, field: Field) -> None:
    add_season_weather(db)
    job_id = queue_job(db, field.id, [SEASON], INPUTS)
    db.commit()

    # A second connection plays the other worker that holds the job's lock
    from api.db.session import engine

    with engine.connect() as other_worker:
        other_worker.begin()
        other_worker.execute(
            select(worker.func.pg_advisory_xact_lock(worker.job_lock_key(job_id)))
        )
        assert worker.take_job(db) == []
        other_worker.rollback()


def test_a_stuck_job_that_another_worker_holds_is_left_alone(
    db: Session, field: Field
) -> None:
    job_id = queue_job(db, field.id, [SEASON], INPUTS)
    [run] = runs_of(db, field)
    now = dt.datetime.now(dt.UTC)
    run.status = RunStatus.running
    run.attempts = 1
    run.started_at = now - dt.timedelta(minutes=16)
    db.commit()

    from api.db.session import engine

    with engine.connect() as other_worker:
        other_worker.begin()
        other_worker.execute(
            select(worker.func.pg_advisory_xact_lock(worker.job_lock_key(job_id)))
        )
        assert worker.requeue_stuck_runs(db, now) == 0
        other_worker.rollback()

    assert run.status == RunStatus.running


def test_the_worker_loads_missing_weather_before_the_run(
    db: Session, field: Field, no_dmi: list[tuple]
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)

    worker.work_once(db, FakeSim())

    assert no_dmi == [(CELL, "06180", dt.date(2026, 8, 31))]
    # The station that the worker looked up is kept on the field
    assert field.wind_station_id == "06180"


def test_a_dmi_outage_queues_the_job_again(
    db: Session, field: Field, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue_job(db, field.id, [SEASON], INPUTS)

    def dmi_is_down(db, cell_id, wind_station_id, until):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(worker, "fetch_missing", dmi_is_down)
    sim = FakeSim()

    worker.work_once(db, sim)

    [run] = runs_of(db, field)
    assert run.status == RunStatus.queued
    assert run.retries == 1
    assert run.retry_at is not None
    assert sim.requests == []


def test_dmi_without_values_for_the_cell_fails_the_job_at_once(
    db: Session, field: Field, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue_job(db, field.id, [SEASON], INPUTS)

    def dmi_has_no_values(db, cell_id, wind_station_id, until):
        raise NoWeatherData("DMI has no rain for 10km_test_1")

    monkeypatch.setattr(worker, "fetch_missing", dmi_has_no_values)

    worker.work_once(db, FakeSim())

    [run] = runs_of(db, field)
    assert run.status == RunStatus.failed
    assert run.error == (
        "Could not load the weather from DMI: DMI has no rain for 10km_test_1"
    )


def test_a_field_without_a_wind_station_waits_while_dmi_is_down(
    db: Session, field: Field, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue_job(db, field.id, [SEASON], INPUTS)
    monkeypatch.setattr(worker, "wind_station_or_none", lambda geometry: None)

    worker.work_once(db, FakeSim())

    [run] = runs_of(db, field)
    assert run.status == RunStatus.queued
    assert run.retries == 1


def test_results_are_dropped_for_a_run_another_worker_took_over(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)

    def slow_sim(body: dict[str, Any]) -> dict[str, Any]:
        # While APSIM runs, the run counts as stuck and a second worker takes it
        db.execute(
            update(SimulationRun)
            .where(SimulationRun.field_id == field.id)
            .values(attempts=SimulationRun.attempts + 1)
        )
        return FakeSim()(body)

    worker.work_once(db, slow_sim)

    [run] = runs_of(db, field)
    db.refresh(run)
    # The second worker owns the run now, so this worker wrote nothing
    assert run.status == RunStatus.running
    assert run.attempts == 2
    daily = db.scalars(select(SimulationDaily).where(SimulationDaily.run_id == run.id))
    assert daily.all() == []


def test_a_field_deleted_during_the_job_does_not_crash_the_worker(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    job_id = queue_job(db, field.id, [SEASON], INPUTS)
    field_id = field.id

    def sim_while_the_user_deletes_the_field(body: dict[str, Any]) -> dict[str, Any]:
        db.delete(db.get(Field, field_id))
        db.flush()
        return FakeSim()(body)

    assert worker.work_once(db, sim_while_the_user_deletes_the_field) == job_id

    assert (
        db.scalars(select(SimulationRun).where(SimulationRun.job_id == job_id)).all()
        == []
    )


def test_the_worker_loop_survives_an_error() -> None:
    def broken_session_factory() -> Session:
        raise ConnectionError("the database is down")

    assert worker.work_safely(broken_session_factory, FakeSim()) is None


def test_the_weather_download_is_kept_when_the_run_fails_later(
    db: Session, field: Field, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)

    def fetch_one_new_day(db, cell_id, wind_station_id, until):
        db.add(WeatherDaily(cell_id=cell_id, date=dt.date(2026, 9, 1), maxt=1.0))
        return 1

    def broken_sim(body: dict[str, Any]) -> dict[str, Any]:
        return {"not members": []}

    monkeypatch.setattr(worker, "fetch_missing", fetch_one_new_day)

    worker.work_once(db, broken_sim)

    [run] = runs_of(db, field)
    assert run.status == RunStatus.failed
    # The weather was committed before the run, so the rollback kept it
    assert db.get(WeatherDaily, (CELL, dt.date(2026, 9, 1))) is not None


def test_the_download_time_does_not_count_toward_stuck(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)
    started = []

    def sim_that_reads_started_at(body: dict[str, Any]) -> dict[str, Any]:
        [run] = runs_of(db, field)
        started.append((run.created_at, run.started_at))
        return FakeSim()(body)

    worker.work_once(db, sim_that_reads_started_at)

    [(created_at, started_at)] = started
    # take_job set started_at to the start of the transaction, the same as
    # created_at here. After the weather, it is renewed to the real time.
    assert started_at > created_at


# Temporary problems (PR B)


def sim_is_restarting(body: dict[str, Any]) -> dict[str, Any]:
    raise worker.TemporaryJobError("The sim service could not be reached: refused")


def test_a_temporary_sim_problem_queues_the_job_again_with_a_wait(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    job_id = queue_job(db, field.id, [SEASON], INPUTS)

    assert worker.work_once(db, sim_is_restarting) == job_id

    [run] = runs_of(db, field)
    assert run.status == RunStatus.queued
    assert run.retries == 1
    assert run.started_at is None
    assert run.error is None
    # The first wait is 15 s, give or take the 20% spread
    wait = (run.retry_at - dt.datetime.now(dt.UTC)).total_seconds()
    assert 10 < wait <= 18


def test_a_job_waiting_for_its_retry_is_skipped_until_its_time(
    db: Session, field: Field
) -> None:
    add_season_weather(db)
    job_id = queue_job(db, field.id, [SEASON], INPUTS)
    worker.work_once(db, sim_is_restarting)
    sim = FakeSim()

    # Still waiting: the worker does not call the sim again
    assert worker.work_once(db, sim) is None
    assert sim.requests == []

    [run] = runs_of(db, field)
    run.retry_at = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
    db.flush()

    # Its time has come, and the sim is back
    assert worker.work_once(db, sim) == job_id
    db.refresh(run)
    assert run.status == RunStatus.done
    assert run.attempts == 2
    assert run.retry_at is None


def test_a_job_fails_after_max_retries(db: Session, field: Field) -> None:
    add_season_weather(db)
    queue_job(db, field.id, [SEASON], INPUTS)
    [run] = runs_of(db, field)
    run.retries = worker.MAX_RETRIES
    db.flush()

    worker.work_once(db, sim_is_restarting)

    db.refresh(run)
    assert run.status == RunStatus.failed
    assert run.error == (
        "The sim service could not be reached: refused. "
        f"Tried {worker.MAX_RETRIES + 1} times, so the job stopped. "
        "Start it again later."
    )


def test_retries_do_not_use_up_the_stuck_run_rule(db: Session, field: Field) -> None:
    queue_job(db, field.id, [SEASON], INPUTS)
    [run] = runs_of(db, field)
    now = dt.datetime.now(dt.UTC)
    # Taken twice, but the first take ended in a temporary problem
    run.status = RunStatus.running
    run.attempts = 2
    run.retries = 1
    run.started_at = now - dt.timedelta(minutes=16)
    db.flush()

    assert worker.requeue_stuck_runs(db, now) == 1

    assert run.status == RunStatus.queued


def sim_answer(status_code: int, **kwargs: Any) -> httpx.Response:
    request = httpx.Request("POST", f"{worker.SIM_URL}/sim/simulate")
    return httpx.Response(status_code, request=request, **kwargs)


@pytest.mark.parametrize(
    ("outcome", "error_type"),
    [
        pytest.param(
            httpx.ConnectError("refused"), worker.TemporaryJobError, id="refused"
        ),
        pytest.param(
            httpx.ConnectTimeout("timed out"),
            worker.TemporaryJobError,
            id="connect timeout",
        ),
        pytest.param(
            httpx.RemoteProtocolError("closed"),
            worker.TemporaryJobError,
            id="restarted",
        ),
        pytest.param(sim_answer(503, text="busy"), worker.TemporaryJobError, id="503"),
        pytest.param(
            sim_answer(502, text="bad gateway"), worker.TemporaryJobError, id="502"
        ),
        pytest.param(
            httpx.ReadTimeout("timed out"), worker.JobError, id="read timeout"
        ),
        pytest.param(sim_answer(500, text="boom"), worker.JobError, id="500"),
        pytest.param(sim_answer(422, text="bad request"), worker.JobError, id="422"),
    ],
)
def test_the_sim_client_tells_temporary_problems_from_real_ones(
    monkeypatch: pytest.MonkeyPatch, outcome: Any, error_type: type[Exception]
) -> None:
    def post(*args: Any, **kwargs: Any) -> httpx.Response:
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(worker.httpx, "post", post)

    with pytest.raises(error_type):
        worker.http_sim_client({})


def test_the_sim_client_reads_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    answer = sim_answer(503, text="busy", headers={"Retry-After": "15"})
    monkeypatch.setattr(worker.httpx, "post", lambda *args, **kwargs: answer)

    with pytest.raises(worker.TemporaryJobError) as error:
        worker.http_sim_client({})

    assert error.value.retry_after == 15


@pytest.mark.parametrize(
    ("retries", "retry_after", "wait"),
    [
        (0, None, 15),
        (1, None, 30),
        (2, None, 60),
        (3, None, 120),
        (4, None, 120),
        (0, 45, 45),  # the sim asked for longer
        (0, 3600, 120),  # but never longer than the cap
    ],
)
def test_the_wait_doubles_up_to_a_cap(
    monkeypatch: pytest.MonkeyPatch,
    retries: int,
    retry_after: float | None,
    wait: float,
) -> None:
    monkeypatch.setattr(worker.random, "uniform", lambda low, high: 1.0)

    assert worker.retry_wait_seconds(retries, retry_after) == wait


def test_the_time_limits_fit_inside_each_other() -> None:
    """The worker waits longer than the sim can take, and a run counts as stuck
    only well after that. The sim's own limits must match the worker's copy."""
    assert worker.SIM_TIMEOUT_SECONDS > (
        worker.SIM_LOCK_WAIT_SECONDS + worker.APSIM_TIMEOUT_SECONDS
    )
    assert worker.SIM_TIMEOUT_SECONDS * 2 < worker.STUCK_AFTER.total_seconds()

    sim_src = Path(__file__).resolve().parents[2] / "sim" / "src" / "sim"
    assert sim_constant(sim_src / "simulate.py", "LOCK_WAIT_SECONDS") == (
        worker.SIM_LOCK_WAIT_SECONDS
    )
    assert sim_constant(sim_src / "apsim.py", "RUN_TIMEOUT_SECONDS") == (
        worker.APSIM_TIMEOUT_SECONDS
    )


def sim_constant(path: Path, name: str) -> int:
    """Read `NAME = 123` from a sim file. The API cannot import the sim package."""
    match = re.search(
        rf"^{name} = (\d+)$", path.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert match, f"{name} not found in {path}"
    return int(match.group(1))
