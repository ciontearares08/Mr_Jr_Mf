"""Tests for the exam demo seed. The db fixture rolls everything back after each test."""

import datetime as dt
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

import pytest
from shapely.geometry import Polygon
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from api.db import demo_seed as demo_seed_module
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
from api.db.models import (
    AppSetting,
    AuthSession,
    Field,
    FieldMember,
    FieldRole,
    SatelliteObservation,
    User,
)
from api.db.models.simulation import RunStatus, SimulationRun
from api.routers.auth import authenticate_user, start_session
from api.weather.ensemble import ENSEMBLE_SEASONS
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


def test_a_new_outline_clears_the_satellite_data_of_the_old_one(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo_seed(db)
    [field] = [f for f in demo_fields(db) if f.name == FLAKKEBJERG_FIELD.name]
    db.add(
        SatelliteObservation(
            field_id=field.id, date=dt.date(2026, 5, 1), clear_fraction=1.0
        )
    )
    field.satellite_checked_from = dt.date(2025, 9, 25)
    field.satellite_checked_until = dt.date(2026, 6, 1)
    db.flush()

    def observations() -> int:
        return db.scalar(
            select(func.count())
            .select_from(SatelliteObservation)
            .where(SatelliteObservation.field_id == field.id)
        )

    # Seeding the same outline again keeps them
    demo_seed(db)
    assert observations() == 1

    # A moved outline drops them, so the new outline is downloaded
    moved = [(lon + 0.001, lat) for lon, lat in FLAKKEBJERG_FIELD.corners]
    monkeypatch.setattr(
        demo_seed_module,
        "FIELDS",
        [
            f if f is not FLAKKEBJERG_FIELD else replace(f, corners=moved)
            for f in FIELDS
        ],
    )
    demo_seed(db)

    db.refresh(field)
    assert observations() == 0
    assert field.satellite_checked_from is None
    assert field.satellite_checked_until is None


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

    assert count(db, SimulationRun) == runs_before + len(field_ids) * len(
        ENSEMBLE_SEASONS
    )


def test_only_the_presenter_is_a_presenter(db: Session) -> None:
    demo_seed(db)

    presenters = {
        user.email: user.is_presenter
        for user in db.scalars(
            select(User).where(User.email.in_([PRESENTER_EMAIL, FARMER_EMAIL]))
        )
    }
    assert presenters == {PRESENTER_EMAIL: True, FARMER_EMAIL: False}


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


def test_a_new_password_ends_the_sessions_of_that_user_only(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    demo_seed(db)
    farmer = db.scalar(select(User).where(User.email == FARMER_EMAIL))
    presenter = db.scalar(select(User).where(User.email == PRESENTER_EMAIL))
    start_session(farmer.id, db)
    start_session(presenter.id, db)
    monkeypatch.setenv(FARMER_PASSWORD_ENV, "a brand new password")

    demo_seed(db)

    assert sessions_of(db, farmer) == 0
    assert sessions_of(db, presenter) == 1


def test_the_same_password_keeps_the_sessions(db: Session) -> None:
    demo_seed(db)
    farmer = db.scalar(select(User).where(User.email == FARMER_EMAIL))
    start_session(farmer.id, db)

    demo_seed(db)

    assert sessions_of(db, farmer) == 1


def sessions_of(db: Session, user: User) -> int:
    return db.scalar(
        select(func.count())
        .select_from(AuthSession)
        .where(AuthSession.user_id == user.id)
    )


def test_new_inputs_queue_a_new_job_while_the_old_one_is_queued(
    db: Session,
) -> None:
    # The old job is still queued, but its inputs are out of date: the demo
    # date moved. Its results would be wrong, so the seed queues a new job.
    demo_seed(db)
    runs_before = count(db, SimulationRun)
    setting = db.get(AppSetting, 1)
    setting.demo_date += dt.timedelta(days=7)
    db.flush()

    demo_seed(db)

    assert count(db, SimulationRun) == runs_before + len(FIELDS) * len(ENSEMBLE_SEASONS)


def test_main_reports_a_missing_demo_date_without_a_traceback(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    db.execute(delete(AppSetting))
    users_before = count(db, User)

    @contextmanager
    def test_session() -> Iterator[Session]:
        yield db

    monkeypatch.setattr(demo_seed_module, "session_local", test_session)
    # main() reads the repo .env; keep the passwords that the fixture set
    monkeypatch.setattr(demo_seed_module, "load_dotenv", lambda *args: None)

    assert demo_seed_module.main() == 1
    assert "Run the migrations first" in capsys.readouterr().err
    assert count(db, User) == users_before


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
