"""Tests for the overview and timeline routes and the result helpers (S4-33).

The tests write finished runs straight into simulation_runs and
simulation_daily, the way the worker does, so they need no sim service.
"""

import datetime as dt
import uuid

import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from api.db.models.app_setting import AppSetting
from api.db.models.field import Field
from api.db.models.satellite_observation import SatelliteObservation
from api.db.models.simulation import RunStatus, SimulationDaily, SimulationRun
from api.db.models.weather_daily import WeatherDaily
from api.jobs.field_jobs import current_inputs_hash
from api.results import (
    RESULTS_VERSION,
    ROOT_ZONE_LAYERS,
    daily_series,
    layer_ranges,
    newest_finished_job,
    range_on,
    stage_dates,
    timeline_days,
)
from api.satellite.consistency import (
    BEHIND_MODEL_NDVI_MARGIN,
    MAX_IMAGE_AGE_DAYS,
    MIN_LAI_FOR_CHECK,
    evaluate_consistency,
    expected_ndvi_for_lai,
)
from api.schemas.overview import ConsistencyStatus

SQUARE = [
    [10.38, 55.40],
    [10.40, 55.40],
    [10.40, 55.41],
    [10.38, 55.41],
    [10.38, 55.40],
]
NEW_FIELD = {
    "name": "Results field",
    "geometry": {"type": "Polygon", "coordinates": [SQUARE]},
    "sowing_window": {"start": "2025-09-15", "end": "2025-10-15"},
}
DEMO_DATE = dt.date(2026, 3, 15)
SOWN = dt.date(2025, 10, 1)
RIPE = dt.date(2026, 8, 10)

# The days APSIM names a stage in the fake run, as the real model does
APSIM_STAGES = {
    dt.date(2025, 10, 1): "Sowing",
    dt.date(2025, 10, 2): "Germination",
    dt.date(2025, 10, 9): "Emergence",
    dt.date(2025, 11, 1): "DoubleRidge",
    dt.date(2026, 4, 1): "MaximumSpikeletPrimordia",
    dt.date(2026, 5, 25): "FlagLeafAppearance",
    dt.date(2026, 6, 5): "HeadEmergence",
    dt.date(2026, 6, 12): "Anthesis",
    dt.date(2026, 6, 20): "MaximumGrainLength",
    dt.date(2026, 7, 25): "EndGrainFill",
    dt.date(2026, 8, 10): "HarvestRipe",
}
# Zadoks per stretch of the season, for the stages APSIM does not name
ZADOKS = [
    (dt.date(2025, 10, 1), 0.0),
    (dt.date(2025, 10, 9), 10.0),
    (dt.date(2025, 11, 20), 21.0),  # Tillering
    (dt.date(2026, 4, 10), 30.0),  # Stem extension
    (dt.date(2026, 5, 25), 39.0),
    (dt.date(2026, 6, 1), 45.0),  # Booting
    (dt.date(2026, 6, 5), 55.0),
    (dt.date(2026, 6, 12), 65.0),
    (dt.date(2026, 6, 20), 71.0),
    (dt.date(2026, 6, 28), 73.0),  # Milk development
    (dt.date(2026, 7, 10), 83.0),  # Dough development
    (dt.date(2026, 7, 25), 87.0),
    (dt.date(2026, 8, 10), 90.0),
]


@pytest.fixture(autouse=True)
def no_dmi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routers.fields.wind_station_or_none", lambda _: None)


@pytest.fixture(autouse=True)
def demo_date(db: Session) -> None:
    db.get(AppSetting, 1).demo_date = DEMO_DATE
    db.flush()


@pytest.fixture
def owner(sign_up: SignUp) -> dict[str, str]:
    _, headers = sign_up()
    return headers


@pytest.fixture
def field_id(client: TestClient, owner: dict[str, str]) -> int:
    response = client.post("/fields", json=NEW_FIELD, headers=owner)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def zadoks_on(date: dt.date) -> float:
    return [z for start, z in ZADOKS if start <= date][-1]


def add_run(
    db: Session,
    field_id: int,
    job_id: uuid.UUID,
    season: str = "2025/26",
    status: RunStatus = RunStatus.done,
    shift_days: int = 0,
    final_yield: float = 7000.0,
    demo_date: dt.date = DEMO_DATE,
    created_at: dt.datetime | None = None,
    results_version: int = RESULTS_VERSION,
    inputs_hash: str = "x" * 64,
) -> SimulationRun:
    """Add one finished run. shift_days moves every stage after 1 March later.

    The default inputs_hash matches no real inputs. Pass hash_for(...) for a
    job that the field's current inputs would reuse.
    """
    run = SimulationRun(
        job_id=job_id,
        field_id=field_id,
        season=season,
        inputs_hash=inputs_hash,
        inputs={"demo_date": demo_date.isoformat(), "results_version": results_version},
        status=status,
        sowing_date=SOWN if status == RunStatus.done else None,
        runtime_ms=2500,
        error="The sim service did not answer" if status == RunStatus.failed else None,
        finished_at=dt.datetime(2026, 3, 15, 8, 0, tzinfo=dt.UTC),
    )
    if created_at:
        run.created_at = created_at
    db.add(run)
    db.flush()
    if status != RunStatus.done:
        return run

    def moved(date: dt.date) -> dt.date:
        return (
            date + dt.timedelta(days=shift_days) if date > dt.date(2026, 3, 1) else date
        )

    stages = {moved(date): name for date, name in APSIM_STAGES.items()}
    last_day = moved(RIPE)
    days = (last_day - SOWN).days + 1
    rows = []
    for i in range(days):
        date = SOWN + dt.timedelta(days=i)
        source = (
            date
            if date <= dt.date(2026, 3, 1)
            else date - dt.timedelta(days=shift_days)
        )
        rows.append(
            SimulationDaily(
                run_id=run.id,
                date=date,
                stage=stages.get(date),
                zadoks=zadoks_on(source),
                lai=round(i / days * 6, 3),
                biomass=float(i * 4),
                # Grows over the last 60 days and reaches final_yield on the last day
                grain_yield=final_yield * max(0, i - days + 61) / 60,
                # In mm per layer, as the sim reports PAWmm
                paw=[15.0, 18.0, 45.0, 45.0, 42.0, 39.0, 36.0],
                # 300 main stems, and the first tillers on 20 November
                stems=300.0 if date < dt.date(2025, 11, 20) else 520.0,
                sw=[0.25] * 7,
            )
        )
    db.add_all(rows)
    db.flush()
    return run


def overview(client: TestClient, field_id: int, headers: dict[str, str]) -> dict:
    response = client.get(f"/fields/{field_id}/overview", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


# The helpers for one run


def test_stage_dates_finds_apsim_and_zadoks_stages(db: Session, field_id: int) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    rows = sorted(run_days(db, run), key=lambda r: r.date)

    dates = stage_dates(rows)

    assert dates["Sowing"] == SOWN
    assert dates["Anthesis"] == dt.date(2026, 6, 12)
    assert dates["HarvestRipe"] == RIPE
    # Tillering starts on the first day with more stems than at sowing
    assert dates["Tillering"] == dt.date(2025, 11, 20)
    # The other stages without an APSIM name start on the first day at their
    # Zadoks code
    assert dates["Booting"] == dt.date(2026, 6, 1)
    assert dates["DoughDevelopment"] == dt.date(2026, 7, 10)


def test_daily_series_sums_the_root_zone_soil_water(db: Session, field_id: int) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    rows = sorted(run_days(db, run), key=lambda r: r.date)

    series = daily_series(rows)

    assert len(series) == len(rows)
    assert ROOT_ZONE_LAYERS == 5
    # The sum of the first 5 layers, in mm
    assert series[0].paw == 15 + 18 + 45 + 45 + 42


def test_tillering_comes_from_the_stem_count_not_from_zadoks(
    db: Session, field_id: int
) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    rows = sorted(run_days(db, run), key=lambda r: r.date)
    # As in the real model: Zadoks never sits at 21 to 29, it jumps to 31
    for row in rows:
        if row.zadoks == 21.0:
            row.zadoks = 20.5
        elif row.zadoks == 30.0:
            row.zadoks = 31.0

    dates = stage_dates(rows)

    assert dates["Tillering"] == dt.date(2025, 11, 20)
    assert dates["StemExtension"] == dt.date(2026, 4, 10)


def test_a_run_without_stem_counts_has_no_tillering(db: Session, field_id: int) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    rows = sorted(run_days(db, run), key=lambda r: r.date)
    for row in rows:
        row.stems = None

    assert "Tillering" not in stage_dates(rows)


def test_a_stage_that_apsim_jumps_over_is_left_out(db: Session, field_id: int) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    rows = sorted(run_days(db, run), key=lambda r: r.date)
    # Zadoks goes straight from flag leaf (39) to heading (55): no Booting (45)
    for row in rows:
        if row.zadoks == 45.0:
            row.zadoks = 55.0

    dates = stage_dates(rows)

    assert "Booting" not in dates
    assert dates["HeadEmergence"] == dt.date(2026, 6, 5)


def run_days(db: Session, run: SimulationRun) -> list[SimulationDaily]:
    return list(db.query(SimulationDaily).filter(SimulationDaily.run_id == run.id))


# The overview


def test_overview_with_one_run(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())

    data = overview(client, field_id, owner)

    assert data["as_of"] == "2026-03-15"
    assert data["field"]["name"] == "Results field"
    assert data["field"]["sowing"] == {
        "status": "sown",
        "date": "2025-10-01",
        "window_start": "2025-09-15",
        "window_end": "2025-10-15",
    }
    # On 15 March the crop has tillered but not started stem extension
    assert data["stage"]["current"] == {
        "code": "Tillering",
        "name": "Tillering",
        "zadoks": 21,
    }
    assert data["stage"]["current_since"] == "2025-11-20"
    assert data["stage"]["stale"] is False
    upcoming = [stage["code"] for stage in data["stage"]["upcoming"]]
    assert upcoming[0] == "StemExtension"
    assert upcoming[-1] == "HarvestRipe"
    # Stages that are not shown to farmers are left out
    assert "MaximumSpikeletPrimordia" not in upcoming
    # With one run, min, median and max are the same
    anthesis = next(s for s in data["stage"]["upcoming"] if s["code"] == "Anthesis")
    assert anthesis["date"] == {
        "min": "2026-06-12",
        "median": "2026-06-12",
        "max": "2026-06-12",
    }

    lai = data["metrics"]["lai"]
    assert lai["value"]["min"] == lai["value"]["median"] == lai["value"]["max"] > 0
    assert lai["unit"] == "m²/m²"
    # The LAI is rated at flowering: 254 of 314 days * 6 = 4.85
    assert lai["rating"] == "good"
    assert data["metrics"]["paw"]["value"]["median"] == 165.0
    assert data["metrics"]["paw"]["unit"] == "mm"
    # 165 of the 187 mm that Flakkebjerg's root zone holds is 88 %
    assert data["metrics"]["paw"]["rating"] == "great"
    assert data["metrics"]["predicted_yield"]["value"]["median"] == 7000.0
    assert data["metrics"]["predicted_yield"]["rating"] == "good"

    # Moist soil, no waterlogging and no sensitive stage before 29 March
    assert data["alerts"]["items"] == []
    assert data["summary"]["source"] == "template"
    assert data["satellite"] is None
    # No weather is stored for this field's cell
    assert data["weather"] is None


def test_overview_alerts_for_dry_soil_waterlogging_and_a_sensitive_stage(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    demo_date = dt.date(2026, 3, 20)
    db.get(AppSetting, 1).demo_date = demo_date
    run = add_run(db, field_id, uuid.uuid4(), demo_date=demo_date)
    for row in run_days(db, run):
        if dt.date(2026, 3, 21) <= row.date <= dt.date(2026, 3, 23):
            # 19 mm of 187 mm is 10 %, below the critical 25 %
            row.paw = [2.0, 2.0, 5.0, 5.0, 5.0, 5.0, 5.0]
        if dt.date(2026, 3, 25) <= row.date <= dt.date(2026, 3, 27):
            # Above DUL + 0.8 * (SAT - DUL) = 0.372 in the top layer
            row.sw = [0.39] * 7
    db.flush()

    data = overview(client, field_id, owner)

    items = data["alerts"]["items"]
    assert [(a["rule"], a["severity"]) for a in items] == [
        ("soil_water_low", "critical"),
        ("waterlogging", "critical"),
        ("sensitive_stage", "warning"),
    ]
    assert [a["id"] for a in items] == [1, 2, 3]
    dry, wet, stage = items
    assert dry["title"] == "Low soil water"
    assert dry["reason"] == "The soil is expected to be dry from 21 to 23 March."
    assert dry["action"] == "Consider whether the field needs irrigation."
    assert dry["opened_on"] == "2026-03-20"
    assert (
        wet["reason"] == "The soil is expected to be waterlogged from 25 to 27 March."
    )
    # Maximum spikelet primordia starts on 1 April, inside the 14 days
    assert stage["reason"].endswith("is expected on 1 April.")
    assert dry["uncertainty"].startswith("Based on one simulated weather season.")
    # On the demo date itself the soil is still moist
    assert data["metrics"]["paw"]["rating"] == "great"


def test_overview_without_a_known_soil_rates_no_water(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    run.inputs = {**run.inputs, "soil_profile": "Atlantis"}
    db.flush()

    data = overview(client, field_id, owner)

    assert data["metrics"]["paw"]["value"]["median"] == 165.0
    assert data["metrics"]["paw"]["rating"] is None
    assert data["metrics"]["predicted_yield"]["rating"] == "good"


def test_overview_ranges_over_several_runs(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    job_id = uuid.uuid4()
    add_run(db, field_id, job_id, "2018/19", shift_days=0, final_yield=6000)
    add_run(db, field_id, job_id, "2019/20", shift_days=4, final_yield=7000)
    add_run(db, field_id, job_id, "2020/21", shift_days=8, final_yield=8000)

    data = overview(client, field_id, owner)

    anthesis = next(s for s in data["stage"]["upcoming"] if s["code"] == "Anthesis")
    assert anthesis["date"] == {
        "min": "2026-06-12",
        "median": "2026-06-16",
        "max": "2026-06-20",
    }
    assert data["metrics"]["predicted_yield"]["value"] == {
        "min": 6000.0,
        "median": 7000.0,
        "max": 8000.0,
    }


def test_an_alert_over_several_runs_names_the_number_of_seasons(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    demo_date = dt.date(2026, 3, 25)
    db.get(AppSetting, 1).demo_date = demo_date
    job_id = uuid.uuid4()
    for season, shift in [("2018/19", 0), ("2019/20", 4), ("2020/21", 8)]:
        add_run(db, field_id, job_id, season, shift_days=shift, demo_date=demo_date)

    [stage] = overview(client, field_id, owner)["alerts"]["items"]

    # Maximum spikelet primordia starts from 1 to 9 April, median 5 April
    assert stage["rule"] == "sensitive_stage"
    assert stage["uncertainty"] == (
        "Based on 3 simulated weather seasons. The real weather can move the dates."
    )


def test_timeline_days_of_a_window_are_the_same_as_of_the_season(
    db: Session, field_id: int
) -> None:
    job_id = uuid.uuid4()
    for season, shift in [("2018/19", 0), ("2019/20", 4), ("2020/21", 8)]:
        add_run(db, field_id, job_id, season, shift_days=shift)
    job = newest_finished_job(db, field_id)
    start, end = dt.date(2026, 8, 5), dt.date(2026, 8, 19)

    season = timeline_days(job)
    window = timeline_days(job, start, end)

    assert window == [day for day in season if start <= day.date < end]
    # After the first run is ripe (10 August), it keeps its last values
    assert window[-1].date == dt.date(2026, 8, 18)
    series = [daily_series(job.days[run.id]) for run in job.runs]
    for day in window:
        assert day.lai == range_on(series, day.date, "lai")
        assert day.paw == range_on(series, day.date, "paw")


def test_a_done_job_with_a_failed_run_ranges_over_the_runs_that_worked(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    # 4 of 5 runs worked: 80%, so the job is done (S5-31)
    job_id = uuid.uuid4()
    for i, season in enumerate(["2016/17", "2017/18", "2018/19", "2019/20"]):
        add_run(db, field_id, job_id, season, final_yield=6000 + 1000 * i)
    add_run(db, field_id, job_id, "2020/21", status=RunStatus.failed)

    data = overview(client, field_id, owner)

    assert data["metrics"]["predicted_yield"]["value"] == {
        "min": 6000.0,
        "median": 7500.0,
        "max": 9000.0,
    }


def test_a_job_with_too_many_failed_runs_is_not_shown(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    # 3 of 5 runs worked: 60%, so the job failed
    job_id = uuid.uuid4()
    for season in ["2016/17", "2017/18", "2018/19"]:
        add_run(db, field_id, job_id, season)
    for season in ["2019/20", "2020/21"]:
        add_run(db, field_id, job_id, season, status=RunStatus.failed)

    response = client.get(f"/fields/{field_id}/overview", headers=owner)

    assert response.status_code == 409


def test_overview_shows_the_stored_weather_of_the_demo_date(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    cell_id = client.get(f"/fields/{field_id}/overview", headers=owner).json()["field"][
        "cell_id"
    ]
    db.add(
        WeatherDaily(
            cell_id=cell_id,
            date=DEMO_DATE,
            maxt=9.0,
            mint=1.0,
            rain=2.5,
            radn=8.0,
            wind_speed=4.2,
        )
    )
    db.flush()

    weather = overview(client, field_id, owner)["weather"]

    assert weather["date"] == "2026-03-15"
    assert weather["temp_c"] == 5.0
    assert weather["temp_min_c"] == 1.0
    assert weather["temp_max_c"] == 9.0
    assert weather["rain_mm"] == 2.5
    assert weather["wind_ms"] == 4.2
    assert weather["humidity_pct"] is None
    assert weather["condition"] is None


def test_overview_falls_back_to_the_last_stored_weather_day(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    cell_id = overview(client, field_id, owner)["field"]["cell_id"]
    # Nothing on the demo date, so the card shows 10 March and says it is old
    db.add(
        WeatherDaily(
            cell_id=cell_id,
            date=dt.date(2026, 3, 10),
            maxt=8.0,
            mint=2.0,
            rain=0.0,
            radn=8.0,
        )
    )
    # A later day without rain data is not complete, so it is skipped
    db.add(
        WeatherDaily(
            cell_id=cell_id,
            date=dt.date(2026, 3, 12),
            maxt=7.0,
            mint=1.0,
            rain=None,
            radn=8.0,
        )
    )
    db.flush()

    weather = overview(client, field_id, owner)["weather"]

    assert weather["date"] == "2026-03-10"
    assert weather["stale"] is True
    assert weather["temp_c"] == 5.0


def test_overview_has_no_weather_when_the_last_day_is_too_old(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    cell_id = overview(client, field_id, owner)["field"]["cell_id"]
    # 8 days before the demo date: older than WEATHER_FALLBACK_DAYS
    db.add(
        WeatherDaily(
            cell_id=cell_id,
            date=DEMO_DATE - dt.timedelta(days=8),
            maxt=8.0,
            mint=2.0,
            rain=0.0,
            radn=8.0,
        )
    )
    db.flush()

    assert overview(client, field_id, owner)["weather"] is None


def test_a_job_for_another_demo_date_is_stale(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4(), demo_date=dt.date(2026, 2, 1))

    data = overview(client, field_id, owner)

    assert data["stage"]["stale"] is True
    assert data["metrics"]["lai"]["stale"] is True


def test_the_newest_finished_job_is_used(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(
        db,
        field_id,
        uuid.uuid4(),
        final_yield=5000,
        created_at=dt.datetime(2026, 3, 1, tzinfo=dt.UTC),
    )
    # A newer job that failed is skipped
    add_run(
        db,
        field_id,
        uuid.uuid4(),
        status=RunStatus.failed,
        created_at=dt.datetime(2026, 3, 2, tzinfo=dt.UTC),
    )

    data = overview(client, field_id, owner)

    assert data["metrics"]["predicted_yield"]["value"]["median"] == 5000.0


@pytest.mark.parametrize("newer_status", [RunStatus.queued, RunStatus.done])
def test_the_job_for_the_demo_date_is_shown_after_the_date_moves_back(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    newer_status: RunStatus,
) -> None:
    # Job A finished for the demo date
    job_a = uuid.uuid4()
    add_run(
        db,
        field_id,
        job_a,
        final_yield=5000,
        inputs_hash=hash_for(db, field_id, DEMO_DATE),
        created_at=later(1),
    )
    # The demo date moved on, and job B was queued for the new date
    new_date = dt.date(2026, 4, 1)
    add_run(
        db,
        field_id,
        uuid.uuid4(),
        status=newer_status,
        demo_date=new_date,
        inputs_hash=hash_for(db, field_id, new_date),
        created_at=later(2),
    )
    # The demo date moved back, so queue_job reuses job A. The setting is
    # still DEMO_DATE here.

    data = overview(client, field_id, owner)
    timeline = client.get(f"/fields/{field_id}/timeline", headers=owner).json()

    # Job A is shown and is not stale, even though job B is newer
    assert data["job_id"] == str(job_a)
    assert data["metrics"]["predicted_yield"]["value"]["median"] == 5000.0
    assert data["stage"]["stale"] is False
    assert data["pending_job"] is None
    assert timeline["stale"] is False
    assert timeline["pending_job"] is None


def test_no_finished_job_gives_409(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4(), status=RunStatus.queued)

    for path in ("overview", "timeline", "timeline/details"):
        response = client.get(f"/fields/{field_id}/{path}", headers=owner)
        assert response.status_code == 409
        assert "no finished simulation" in response.json()["detail"]


def test_a_user_who_is_not_a_member_gets_404(
    client: TestClient, db: Session, field_id: int, sign_up: SignUp
) -> None:
    add_run(db, field_id, uuid.uuid4())
    _, stranger = sign_up()

    for path in ("overview", "timeline", "timeline/details"):
        response = client.get(f"/fields/{field_id}/{path}", headers=stranger)
        assert response.status_code == 404


# The timeline


def test_timeline_marks_past_current_and_upcoming_stages(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())

    response = client.get(f"/fields/{field_id}/timeline", headers=owner)

    assert response.status_code == 200, response.text
    stages = {stage["code"]: stage for stage in response.json()["stages"]}
    assert stages["Sowing"]["status"] == "past"
    assert stages["Sowing"]["basis"] == "simulated_observed"
    assert stages["Sowing"]["note"].startswith("Sow into a moist")
    assert stages["Tillering"]["status"] == "current"
    assert stages["Anthesis"]["status"] == "upcoming"
    assert stages["Anthesis"]["basis"] == "predicted"
    assert stages["Anthesis"]["runs_reached"] == stages["Anthesis"]["runs_total"] == 1
    assert "DoubleRidge" not in stages


def test_timeline_details_has_one_row_per_simulated_day(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())

    response = client.get(f"/fields/{field_id}/timeline/details", headers=owner)

    assert response.status_code == 200, response.text
    data = response.json()
    days = data["days"]
    assert len(days) == (RIPE - SOWN).days + 1
    assert days[0]["date"] == "2025-10-01"
    # The stage of a day is the last stage APSIM named on or before it
    assert days[0]["stage_code"] == "Sowing"
    assert (
        next(d for d in days if d["date"] == "2025-10-05")["stage_code"]
        == "Germination"
    )
    assert data["units"]["paw"] == "mm"


def test_timeline_details_has_soil_layers_and_weather(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    cell_id = overview(client, field_id, owner)["field"]["cell_id"]
    db.add(
        WeatherDaily(
            cell_id=cell_id,
            date=dt.date(2026, 3, 1),
            maxt=9.0,
            mint=1.0,
            rain=2.5,
            radn=8.0,
        )
    )
    # After the demo date: the page must not show it as observed weather
    db.add(
        WeatherDaily(
            cell_id=cell_id,
            date=dt.date(2026, 4, 1),
            maxt=15.0,
            mint=5.0,
            rain=1.0,
            radn=8.0,
        )
    )
    db.flush()

    data = client.get(f"/fields/{field_id}/timeline/details", headers=owner).json()
    by_date = {day["date"]: day for day in data["days"]}

    first = by_date["2025-10-01"]
    assert len(first["paw_layers"]) == 7
    assert first["paw_layers"][0]["median"] == 15.0
    assert first["sw_layers"][0]["median"] == 0.25
    # add_run stores no nitrogen, so the series is null and not zero
    assert first["biomass_n"] is None
    assert by_date["2026-03-01"]["temp_c"] == 5.0
    assert by_date["2026-03-01"]["rain_mm"] == 2.5
    assert by_date["2026-04-01"]["temp_c"] is None
    assert by_date["2026-03-02"]["temp_c"] is None
    assert data["units"]["paw_layers"] == "mm"
    assert data["units"]["temp_c"] == "°C"


def test_layer_ranges_spans_the_runs_layer_by_layer() -> None:
    ranges = layer_ranges([(1.0, 10.0), (3.0, 30.0), None])

    assert ranges is not None
    assert [(r.min, r.median, r.max) for r in ranges] == [
        (1.0, 2.0, 3.0),
        (10.0, 20.0, 30.0),
    ]


def test_layer_ranges_is_none_without_layers() -> None:
    assert layer_ranges([None, None]) is None
    # A layer that no run knows makes the whole series unknown
    assert layer_ranges([(1.0, None)]) is None


def test_a_job_from_an_older_sim_output_is_stale(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4(), results_version=1)

    data = overview(client, field_id, owner)

    assert data["stage"]["stale"] is True
    assert data["metrics"]["paw"]["stale"] is True


def test_a_metric_without_data_is_null_and_not_zero(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    # Layer 3 is missing on every day, so the root zone has no value
    for day in run_days(db, run):
        day.paw = [15.0, 18.0, None, 45.0, 42.0, 39.0, 36.0]
    db.flush()

    paw = overview(client, field_id, owner)["metrics"]["paw"]

    assert paw["value"] is None
    assert paw["unit"] == "mm"


def later(hours: int) -> dt.datetime:
    """A creation time after the first job that POST /fields queued."""
    return dt.datetime.now(dt.UTC) + dt.timedelta(hours=hours)


def hash_for(db: Session, field_id: int, demo_date: dt.date) -> str:
    """The inputs_hash of a job queued for the field on this demo date."""
    return current_inputs_hash(db, db.get(Field, field_id), demo_date)


def test_no_pending_job_when_the_newest_job_is_shown(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(
        db,
        field_id,
        uuid.uuid4(),
        inputs_hash=hash_for(db, field_id, DEMO_DATE),
        created_at=later(1),
    )

    data = overview(client, field_id, owner)
    timeline = client.get(f"/fields/{field_id}/timeline", headers=owner).json()

    assert data["pending_job"] is None
    assert timeline["pending_job"] is None


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (RunStatus.queued, None),
        (RunStatus.failed, "The sim service did not answer"),
    ],
)
def test_a_newer_job_is_pending_while_the_older_results_are_shown(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    status: RunStatus,
    error: str | None,
) -> None:
    older = uuid.uuid4()
    add_run(db, field_id, older, created_at=later(1))
    # The presenter moved the demo date, and a job for the new date was queued
    new_date = dt.date(2026, 4, 1)
    db.get(AppSetting, 1).demo_date = new_date
    newer = uuid.uuid4()
    add_run(
        db,
        field_id,
        newer,
        status=status,
        demo_date=new_date,
        inputs_hash=hash_for(db, field_id, new_date),
        created_at=later(2),
    )

    data = overview(client, field_id, owner)
    timeline = client.get(f"/fields/{field_id}/timeline", headers=owner).json()

    # The finished job for the old date is still shown, marked stale
    assert data["job_id"] == str(older)
    assert data["stage"]["stale"] is True
    for pending in (data["pending_job"], timeline["pending_job"]):
        assert pending["id"] == str(newer)
        assert pending["status"] == status.value
        assert pending["error"] == error
        assert pending["demo_date"] == "2026-04-01"


def test_the_409_says_why_the_last_run_failed(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    # Newer than the first job that POST /fields queued, which is still queued
    add_run(db, field_id, uuid.uuid4(), status=RunStatus.failed, created_at=later(1))

    for path in ("overview", "timeline", "timeline/details"):
        response = client.get(f"/fields/{field_id}/{path}", headers=owner)

        assert response.status_code == 409
        detail = response.json()["detail"]
        assert "no finished simulation" in detail
        assert "The last run failed: The sim service did not answer." in detail
        assert "The owner can start it again." in detail
        assert "POST" not in detail


def test_the_409_says_when_the_newest_run_is_still_waiting(
    client: TestClient, field_id: int, owner: dict[str, str]
) -> None:
    # Only the first job that POST /fields queued
    response = client.get(f"/fields/{field_id}/overview", headers=owner)

    assert response.status_code == 409
    assert "The newest run is queued" in response.json()["detail"]


# Satellite overview & consistency check (S6-37)


def add_satellite_obs(
    db: Session,
    field_id: int,
    date: dt.date,
    *,
    clear_fraction: float = 0.95,
    ndvi: float | None = 0.72,
    fetched_at: dt.datetime | None = None,
) -> SatelliteObservation:
    obs = SatelliteObservation(
        field_id=field_id,
        date=date,
        clear_fraction=clear_fraction,
        ndvi=ndvi,
        fetched_at=fetched_at or dt.datetime(2026, 3, 14, 9, 0, tzinfo=dt.UTC),
    )
    db.add(obs)
    db.flush()
    return obs


def test_overview_satellite_on_track(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # /overview must never call Copernicus synchronously (NFR-01)
    monkeypatch.setattr(
        "api.satellite.sentinel.fetch_band_means",
        lambda *args, **kwargs: pytest.fail("overview must not call Copernicus"),
    )
    add_run(db, field_id, uuid.uuid4())
    # Clear image 5 days before DEMO_DATE (LAI ~ 3.0 -> expected NDVI ~ 0.73)
    add_satellite_obs(
        db, field_id, dt.date(2026, 3, 10), clear_fraction=0.95, ndvi=0.72
    )
    # Cloudy image more recently is ignored for observed_on/mean_ndvi
    add_satellite_obs(
        db, field_id, dt.date(2026, 3, 13), clear_fraction=0.40, ndvi=0.10
    )
    # Future clear image after DEMO_DATE is ignored
    add_satellite_obs(
        db, field_id, dt.date(2026, 3, 20), clear_fraction=0.98, ndvi=0.20
    )

    data = overview(client, field_id, owner)
    sat = data["satellite"]

    assert sat is not None
    assert sat["observed_on"] == "2026-03-10"
    assert sat["mean_ndvi"] == 0.72
    assert sat["consistency"] == "on_track"
    assert sat["stale"] is False
    assert sat["weakest_area"] is None
    assert sat["ndvi_image_url"] is None
    assert sat["true_color_image_url"] is None
    assert sat["updated_at"].startswith("2026-03-10")
    assert sat["image_bounds"] == [[55.4, 10.38], [55.41, 10.4]]
    assert len(sat["legend"]) == 5


def test_overview_satellite_behind_model(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    # Simulated LAI on 2026-03-10 is ~3.0 (expected NDVI ~0.73); 0.35 is well below
    add_satellite_obs(
        db, field_id, dt.date(2026, 3, 10), clear_fraction=0.96, ndvi=0.35
    )

    data = overview(client, field_id, owner)
    sat = data["satellite"]

    assert sat is not None
    assert sat["observed_on"] == "2026-03-10"
    assert sat["mean_ndvi"] == 0.35
    assert sat["consistency"] == "behind_model"
    assert sat["stale"] is False
    assert "10 March" in data["summary"]["text"]
    assert "less green than expected" in data["summary"]["text"]


def test_overview_satellite_not_enough_data_when_image_is_stale(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    # 30 days before DEMO_DATE (exceeds MAX_IMAGE_AGE_DAYS = 21)
    add_satellite_obs(
        db, field_id, dt.date(2026, 2, 13), clear_fraction=0.95, ndvi=0.70
    )

    data = overview(client, field_id, owner)
    sat = data["satellite"]

    assert sat is not None
    assert sat["observed_on"] == "2026-02-13"
    assert sat["mean_ndvi"] == 0.7
    assert sat["consistency"] == "not_enough_data"
    assert sat["stale"] is True


def test_overview_satellite_not_enough_data_when_lai_near_zero(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    run = add_run(db, field_id, uuid.uuid4())
    for row in run_days(db, run):
        if row.date == dt.date(2026, 3, 10):
            row.lai = 0.2
    db.flush()
    add_satellite_obs(
        db, field_id, dt.date(2026, 3, 10), clear_fraction=0.95, ndvi=0.20
    )

    data = overview(client, field_id, owner)
    sat = data["satellite"]

    assert sat is not None
    assert sat["observed_on"] == "2026-03-10"
    assert sat["consistency"] == "not_enough_data"
    assert sat["stale"] is False


def test_overview_satellite_not_enough_data_when_only_cloudy_images(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    add_satellite_obs(
        db, field_id, dt.date(2026, 3, 12), clear_fraction=0.25, ndvi=None
    )

    data = overview(client, field_id, owner)
    sat = data["satellite"]

    assert sat is not None
    assert sat["observed_on"] is None
    assert sat["mean_ndvi"] is None
    assert sat["ndvi_image_url"] is None
    assert sat["consistency"] == "not_enough_data"
    assert sat["stale"] is True


def test_overview_satellite_ignores_prior_season_observations(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())
    # Before sowing_window_start (2025-09-15)
    add_satellite_obs(
        db, field_id, dt.date(2025, 6, 15), clear_fraction=0.95, ndvi=0.75
    )

    data = overview(client, field_id, owner)

    assert data["satellite"] is None


def test_overview_satellite_none_when_no_observations(
    client: TestClient, db: Session, field_id: int, owner: dict[str, str]
) -> None:
    add_run(db, field_id, uuid.uuid4())

    data = overview(client, field_id, owner)

    assert data["satellite"] is None


def test_evaluate_consistency_boundaries() -> None:
    demo = dt.date(2026, 4, 15)
    expected_at_min_lai = expected_ndvi_for_lai(MIN_LAI_FOR_CHECK)
    expected_at_2 = expected_ndvi_for_lai(2.0)

    # Exact age boundary: 21 days is still recent, 22 days is not_enough_data
    assert (
        evaluate_consistency(
            expected_at_2,
            demo - dt.timedelta(days=MAX_IMAGE_AGE_DAYS),
            demo,
            2.0,
        )
        is ConsistencyStatus.on_track
    )
    assert (
        evaluate_consistency(
            expected_at_2,
            demo - dt.timedelta(days=MAX_IMAGE_AGE_DAYS + 1),
            demo,
            2.0,
        )
        is ConsistencyStatus.not_enough_data
    )
    # Observation after demo_date
    assert (
        evaluate_consistency(expected_at_2, demo + dt.timedelta(days=1), demo, 2.0)
        is ConsistencyStatus.not_enough_data
    )
    # Exact LAI boundary: below MIN_LAI_FOR_CHECK is not_enough_data, at it is checked
    assert (
        evaluate_consistency(0.1, demo, demo, MIN_LAI_FOR_CHECK - 0.01)
        is ConsistencyStatus.not_enough_data
    )
    assert (
        evaluate_consistency(expected_at_min_lai, demo, demo, MIN_LAI_FOR_CHECK)
        is ConsistencyStatus.on_track
    )
    # Exact NDVI margin boundary: at expected - margin is on_track, just below is behind_model
    threshold = expected_at_2 - BEHIND_MODEL_NDVI_MARGIN
    assert (
        evaluate_consistency(threshold, demo, demo, 2.0) is ConsistencyStatus.on_track
    )
    assert (
        evaluate_consistency(threshold - 1e-4, demo, demo, 2.0)
        is ConsistencyStatus.behind_model
    )
