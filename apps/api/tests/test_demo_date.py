"""Tests for moving the demo date (S5-33). They need the Postgres database."""

import datetime as dt

import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from geoalchemy2 import WKTElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db.models.app_setting import AppSetting
from api.db.models.field import Field
from api.db.models.simulation import SimulationRun
from api.db.models.user import User
from api.jobs.field_jobs import current_inputs_hash
from api.jobs.status import current_job_runs, job_status
from api.schemas.job import JobStatus
from api.weather.ensemble import ENSEMBLE_SEASONS

NEW_DATE = dt.date(2026, 5, 1)


@pytest.fixture
def presenter(sign_up: SignUp, db: Session) -> dict[str, str]:
    email, headers = sign_up()
    db.scalar(select(User).where(User.email == email)).is_presenter = True
    db.flush()
    return headers


@pytest.fixture
def fields(db: Session) -> list[Field]:
    """Two fields: one with a sowing date and one with a sowing window."""
    fields = [
        Field(
            name="Demo date field 1",
            geom=WKTElement(
                "POLYGON((12.50 55.60, 12.52 55.60, 12.52 55.61, 12.50 55.60))",
                srid=4326,
            ),
            area_ha=1.0,
            cell_id="10km_test_1",
            sowing_date=dt.date(2025, 9, 20),
        ),
        Field(
            name="Demo date field 2",
            geom=WKTElement(
                "POLYGON((10.10 56.10, 10.12 56.10, 10.12 56.11, 10.10 56.10))",
                srid=4326,
            ),
            area_ha=2.0,
            cell_id="10km_test_2",
            sowing_window_start=dt.date(2025, 9, 15),
            sowing_window_end=dt.date(2025, 10, 15),
        ),
    ]
    db.add_all(fields)
    db.flush()
    return fields


def move(client: TestClient, headers: dict[str, str], date: str) -> object:
    return client.put("/settings/demo-date", json={"demo_date": date}, headers=headers)


def jobs_of(db: Session, field: Field) -> int:
    return db.scalar(
        select(func.count(func.distinct(SimulationRun.job_id))).where(
            SimulationRun.field_id == field.id
        )
    )


def test_a_presenter_moves_the_date_and_every_field_gets_a_queued_job(
    client: TestClient, db: Session, presenter: dict[str, str], fields: list[Field]
) -> None:
    response = move(client, presenter, NEW_DATE.isoformat())

    assert response.status_code == 200, response.text
    assert response.json() == "2026-05-01"
    assert client.get("/settings/demo-date").json() == "2026-05-01"
    for field in fields:
        assert jobs_of(db, field) == 1
        runs = current_job_runs(db, field.id, current_inputs_hash(db, field, NEW_DATE))
        # The ensemble job for the new date
        assert [run.season for run in runs] == list(ENSEMBLE_SEASONS)
        assert job_status(runs) == JobStatus.queued
        assert runs[0].inputs["demo_date"] == "2026-05-01"


def test_moving_to_the_same_date_again_queues_nothing_new(
    client: TestClient, db: Session, presenter: dict[str, str], fields: list[Field]
) -> None:
    move(client, presenter, NEW_DATE.isoformat())
    move(client, presenter, NEW_DATE.isoformat())

    assert [jobs_of(db, field) for field in fields] == [1, 1]


def test_moving_back_reuses_the_job_of_the_earlier_date(
    client: TestClient, db: Session, presenter: dict[str, str], fields: list[Field]
) -> None:
    move(client, presenter, "2026-03-15")
    move(client, presenter, NEW_DATE.isoformat())
    move(client, presenter, "2026-03-15")

    # One job for 15 March and one for 1 May, not a third one
    assert [jobs_of(db, field) for field in fields] == [2, 2]


def test_a_normal_user_gets_403_and_the_date_stays(
    client: TestClient, db: Session, sign_up: SignUp, fields: list[Field]
) -> None:
    before = db.get(AppSetting, 1).demo_date
    _, headers = sign_up()

    response = move(client, headers, NEW_DATE.isoformat())

    assert response.status_code == 403
    assert response.json()["detail"] == "Only the presenter can move the demo date"
    assert db.get(AppSetting, 1).demo_date == before
    assert [jobs_of(db, field) for field in fields] == [0, 0]


def test_without_a_login_it_is_401(client: TestClient) -> None:
    assert move(client, {}, NEW_DATE.isoformat()).status_code == 401


@pytest.mark.parametrize("date", ["2025-08-31", "2026-09-01"])
def test_a_date_outside_the_season_is_422(
    client: TestClient, db: Session, presenter: dict[str, str], date: str
) -> None:
    before = db.get(AppSetting, 1).demo_date

    response = move(client, presenter, date)

    assert response.status_code == 422
    assert "2025-09-01 to 2026-08-31" in response.json()["detail"]
    assert db.get(AppSetting, 1).demo_date == before


@pytest.mark.parametrize("date", ["2025-09-01", "2026-08-31"])
def test_the_first_and_last_day_of_the_season_are_allowed(
    client: TestClient, presenter: dict[str, str], date: str
) -> None:
    assert move(client, presenter, date).status_code == 200


def test_me_tells_if_the_user_is_a_presenter(
    client: TestClient, presenter: dict[str, str], sign_up: SignUp
) -> None:
    _, normal = sign_up()

    assert client.get("/auth/me", headers=presenter).json()["is_presenter"] is True
    assert client.get("/auth/me", headers=normal).json()["is_presenter"] is False


def test_a_new_user_is_not_a_presenter(client: TestClient, db: Session) -> None:
    response = client.post(
        "/auth/register",
        json={"email": "new.user@example.com", "password": "correct horse battery"},
    )

    assert response.status_code == 201, response.text
    user = db.scalar(select(User).where(User.email == "new.user@example.com"))
    assert user.is_presenter is False
