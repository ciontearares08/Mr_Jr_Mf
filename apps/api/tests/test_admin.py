"""Tests for the admin page and the admin's access to fields in demo mode."""

import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_field_results import (  # noqa: F401 - fixtures
    demo_date,
    field_id,
    no_dmi,
    owner,
)

from api.db.models.simulation import RunStatus, SimulationRun
from api.db.models.user import User


@pytest.fixture
def admin(sign_up: SignUp, db: Session) -> dict[str, str]:
    email, headers = sign_up()
    db.execute(update(User).where(User.email == email).values(is_presenter=True))
    db.commit()
    return headers


@pytest.fixture
def demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")


@pytest.fixture
def live(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEMO_MODE", raising=False)


ROUTES = ["/admin/overview", "/admin/jobs", "/admin/errors", "/admin/fields"]


@pytest.mark.parametrize("route", ROUTES)
def test_only_the_admin_sees_the_admin_routes(
    client: TestClient,
    owner: dict[str, str],  # noqa: F811
    demo: None,
    route: str,
) -> None:
    assert client.get(route, headers=owner).status_code == 403
    assert client.get(route).status_code == 401


def test_the_overview_counts_the_new_field_and_its_queued_job(
    client: TestClient,
    field_id: int,  # noqa: F811
    admin: dict[str, str],
    demo: None,
) -> None:
    response = client.get("/admin/overview", headers=admin)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["demo_mode"] is True
    assert body["fields"] >= 1
    assert body["jobs"]["queued"] >= 1
    assert body["worker"]["queued_runs"] >= 1
    assert body["worker"]["oldest_queued_at"] is not None


def test_the_jobs_and_errors_name_the_field_only_in_demo_mode(
    client: TestClient,
    db: Session,
    field_id: int,  # noqa: F811
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = db.scalars(
        select(SimulationRun).where(SimulationRun.field_id == field_id)
    ).first()
    db.execute(
        update(SimulationRun)
        .where(SimulationRun.job_id == run.job_id)
        .values(status=RunStatus.failed, error="The sim service did not answer.")
    )
    db.commit()

    monkeypatch.setenv("DEMO_MODE", "true")
    [job] = [
        j
        for j in client.get("/admin/jobs", headers=admin).json()
        if j["field_id"] == field_id
    ]
    errors = [
        e
        for e in client.get("/admin/errors", headers=admin).json()
        if e["field_id"] == field_id
    ]
    assert job["status"] == "failed"
    assert job["error"] == "The sim service did not answer."
    assert job["field_name"]
    assert errors and errors[0]["field_name"] == job["field_name"]

    monkeypatch.delenv("DEMO_MODE")
    [job] = [
        j
        for j in client.get("/admin/jobs", headers=admin).json()
        if j["field_id"] == field_id
    ]
    assert job["field_name"] is None


def test_the_field_list_shows_the_owner_only_in_demo_mode(
    client: TestClient,
    field_id: int,  # noqa: F811
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")
    response = client.get("/admin/fields", headers=admin)
    [field] = [f for f in response.json() if f["id"] == field_id]
    assert field["members"] == 1
    assert len(field["owners"]) == 1
    assert field["last_job_status"] == "queued"

    monkeypatch.delenv("DEMO_MODE")
    assert client.get("/admin/fields", headers=admin).status_code == 404


def test_in_demo_mode_the_admin_views_any_field_but_cannot_change_it(
    client: TestClient,
    field_id: int,  # noqa: F811
    admin: dict[str, str],
    demo: None,
) -> None:
    response = client.get(f"/fields/{field_id}", headers=admin)
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "viewer"
    assert client.get(f"/fields/{field_id}/runs", headers=admin).status_code == 200

    rename = client.patch(f"/fields/{field_id}", json={"name": "Mine"}, headers=admin)
    assert rename.status_code == 404
    assert client.delete(f"/fields/{field_id}", headers=admin).status_code == 404


def test_outside_demo_mode_the_admin_cannot_open_other_fields(
    client: TestClient,
    field_id: int,  # noqa: F811
    admin: dict[str, str],
    live: None,
) -> None:
    assert client.get(f"/fields/{field_id}", headers=admin).status_code == 404


def test_in_demo_mode_other_users_still_cannot_open_the_field(
    client: TestClient,
    sign_up: SignUp,
    field_id: int,  # noqa: F811
    demo: None,
) -> None:
    _, stranger = sign_up()
    assert client.get(f"/fields/{field_id}", headers=stranger).status_code == 404
