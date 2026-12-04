"""Tests for the exam demo seed. The db fixture rolls everything back after each test."""

import pytest
from shapely.geometry import Polygon
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from api.db.demo_seed import (
    FARMER_EMAIL,
    FARMER_PASSWORD_ENV,
    FIELDS,
    FLAKKEBJERG_FIELD,
    PRESENTER_EMAIL,
    PRESENTER_PASSWORD_ENV,
    DemoSeedError,
    demo_seed,
)
from api.db.models import Field, FieldMember, FieldRole, User
from api.db.models.simulation import RunStatus, SimulationRun
from api.routers.auth import authenticate_user
from api.weather.grid import cell_for_geometry, is_inside_dmi_grid

PRESENTER_PASSWORD = "presenter password 1"
FARMER_PASSWORD = "farmer password 1234"


@pytest.fixture(autouse=True)
def passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PRESENTER_PASSWORD_ENV, PRESENTER_PASSWORD)
    monkeypatch.setenv(FARMER_PASSWORD_ENV, FARMER_PASSWORD)


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model))


def demo_fields(db: Session) -> list[Field]:
    return list(
        db.scalars(
            select(Field)
            .join(FieldMember)
            .join(User)
            .where(User.email == FARMER_EMAIL, FieldMember.role == FieldRole.owner)
            .order_by(Field.name)
        )
    )


def test_seed_creates_two_users_and_two_fields_in_different_cells(db: Session) -> None:
    demo_seed(db)

    fields = demo_fields(db)
    assert sorted(field.name for field in fields) == sorted(f.name for f in FIELDS)
    assert len({field.cell_id for field in fields}) == 2
    for field in fields:
        roles = dict(
            db.execute(
                select(User.email, FieldMember.role)
                .join(FieldMember)
                .where(FieldMember.field_id == field.id)
            ).all()
        )
        assert roles == {
            FARMER_EMAIL: FieldRole.owner,
            PRESENTER_EMAIL: FieldRole.viewer,
        }


def test_one_field_has_a_window_and_the_other_a_sowing_date(db: Session) -> None:
    demo_seed(db)

    fields = demo_fields(db)
    assert sorted(field.sowing_date is None for field in fields) == [False, True]
    for field in fields:
        if field.sowing_date is None:
            assert field.sowing_window_start < field.sowing_window_end


def test_seed_queues_one_job_per_field(db: Session) -> None:
    demo_seed(db)

    for field in demo_fields(db):
        jobs = db.scalars(
            select(SimulationRun.job_id)
            .where(SimulationRun.field_id == field.id)
            .distinct()
        ).all()
        assert len(jobs) == 1


def test_seeding_twice_changes_nothing(db: Session) -> None:
    demo_seed(db)
    counts = [count(db, model) for model in (User, Field, FieldMember, SimulationRun)]
    hashes = dict(db.execute(select(User.email, User.password_hash)).all())

    demo_seed(db)

    assert [
        count(db, model) for model in (User, Field, FieldMember, SimulationRun)
    ] == counts
    assert dict(db.execute(select(User.email, User.password_hash)).all()) == hashes


def test_seeding_again_keeps_the_wind_station_the_worker_found(db: Session) -> None:
    demo_seed(db)
    [field] = [f for f in demo_fields(db) if f.name == FLAKKEBJERG_FIELD.name]
    assert FLAKKEBJERG_FIELD.wind_station_id is None
    field.wind_station_id = "06135"  # What the worker writes on the first job
    db.flush()

    demo_seed(db)

    db.refresh(field)
    assert field.wind_station_id == "06135"


def test_a_failed_job_is_queued_again(db: Session) -> None:
    demo_seed(db)
    runs_before = count(db, SimulationRun)
    field_ids = [field.id for field in demo_fields(db)]
    db.execute(
        update(SimulationRun)
        .where(SimulationRun.field_id.in_(field_ids))
        .values(status=RunStatus.failed, error="DMI is down")
    )

    demo_seed(db)

    assert count(db, SimulationRun) == runs_before + len(field_ids)


def test_the_users_can_log_in(db: Session) -> None:
    demo_seed(db)

    assert authenticate_user(PRESENTER_EMAIL, PRESENTER_PASSWORD, db) is not None
    assert authenticate_user(FARMER_EMAIL, FARMER_PASSWORD, db) is not None


def test_a_new_password_in_the_environment_replaces_the_old_one(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo_seed(db)
    monkeypatch.setenv(FARMER_PASSWORD_ENV, "a brand new password")

    demo_seed(db)

    assert authenticate_user(FARMER_EMAIL, "a brand new password", db) is not None
    assert authenticate_user(FARMER_EMAIL, FARMER_PASSWORD, db) is None


@pytest.mark.parametrize("password", [None, "", "too short"])
def test_seed_refuses_a_missing_or_short_password(
    db: Session, monkeypatch: pytest.MonkeyPatch, password: str | None
) -> None:
    if password is None:
        monkeypatch.delenv(PRESENTER_PASSWORD_ENV)
    else:
        monkeypatch.setenv(PRESENTER_PASSWORD_ENV, password)
    users_before = count(db, User)

    with pytest.raises(DemoSeedError, match=PRESENTER_PASSWORD_ENV):
        demo_seed(db)

    assert count(db, User) == users_before


@pytest.mark.parametrize("seed_field", FIELDS, ids=lambda f: f.name)
def test_the_written_cell_matches_the_field_corners(seed_field) -> None:
    polygon = Polygon(seed_field.corners)

    assert polygon.is_valid
    assert is_inside_dmi_grid(polygon)
    assert cell_for_geometry(polygon) == seed_field.cell_id
