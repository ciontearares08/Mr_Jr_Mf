import datetime as dt
import uuid

import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.db.models.field_event import FieldEvent
from api.db.models.field_member import FieldMember, FieldRole
from api.db.models.simulation import SimulationRun
from api.jobs.field_jobs import current_inputs_hash, job_inputs
from api.jobs.worker import simulate_request
from api.settings import get_demo_date

FIELD_PAYLOAD = {
    "name": "Action test field",
    "geometry": {
        "type": "Polygon",
        "coordinates": [
            [
                [12.56, 55.67],
                [12.57, 55.67],
                [12.57, 55.68],
                [12.56, 55.68],
                [12.56, 55.67],
            ]
        ],
    },
    "sowing_date": "2025-09-25",
}


@pytest.fixture(autouse=True)
def no_dmi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routers.fields.wind_station_or_none", lambda _: None)


@pytest.fixture
def owner_and_field(client: TestClient, sign_up: SignUp) -> tuple[dict[str, str], int]:
    _, headers = sign_up()
    response = client.post("/fields", json=FIELD_PAYLOAD, headers=headers)
    assert response.status_code == 201, response.text
    return headers, response.json()["id"]


def test_owner_can_log_list_and_delete_events(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
) -> None:
    headers, field_id = owner_and_field
    demo_date = get_demo_date(db)
    day = min(demo_date, dt.date(2026, 3, 10))

    created = client.post(
        f"/fields/{field_id}/events",
        json={"type": "irrigation", "date": day.isoformat(), "amount": 25.5},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["type"] == "irrigation"
    assert body["amount"] == 25.5
    assert body["unit"] == "mm"
    assert body["created_by_email"] is not None
    job_id = uuid.UUID(body["job_id"])

    # Job inputs include the canonical event
    run = db.scalar(
        select(SimulationRun).where(SimulationRun.job_id == job_id).limit(1)
    )
    assert run is not None
    assert run.inputs["events"] == [
        {
            "type": "irrigation",
            "date": day.isoformat(),
            "amount": 25.5,
            "unit": "mm",
        }
    ]

    listed = client.get(f"/fields/{field_id}/events", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == body["id"]

    # Deleting re-queues a job without the event
    deleted = client.delete(f"/fields/{field_id}/events/{body['id']}", headers=headers)
    assert deleted.status_code == 200
    delete_job_id = uuid.UUID(deleted.json()["job_id"])
    assert delete_job_id != job_id
    assert client.get(f"/fields/{field_id}/events", headers=headers).json() == []


def test_readding_same_event_reuses_finished_job_hash(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
) -> None:
    headers, field_id = owner_and_field
    day = min(get_demo_date(db), dt.date(2026, 3, 5))
    payload = {"type": "fertiliser", "date": day.isoformat(), "amount": 80}

    first = client.post(f"/fields/{field_id}/events", json=payload, headers=headers)
    assert first.status_code == 201
    first_job = first.json()["job_id"]
    event_id = first.json()["id"]

    client.delete(f"/fields/{field_id}/events/{event_id}", headers=headers)

    second = client.post(f"/fields/{field_id}/events", json=payload, headers=headers)
    assert second.status_code == 201
    # Canonical hash excludes id/created_at, so the existing job is reused
    assert second.json()["job_id"] == first_job


def test_viewer_can_read_but_not_write_events(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
    sign_up: SignUp,
) -> None:
    owner_headers, field_id = owner_and_field
    _, viewer_headers = sign_up()
    viewer_id = client.get("/auth/me", headers=viewer_headers).json()["id"]
    db.add(FieldMember(field_id=field_id, user_id=viewer_id, role=FieldRole.viewer))
    db.commit()

    day = min(get_demo_date(db), dt.date(2026, 3, 1))
    created = client.post(
        f"/fields/{field_id}/events",
        json={"type": "fertiliser", "date": day.isoformat(), "amount": 60},
        headers=owner_headers,
    )
    event_id = created.json()["id"]

    assert (
        client.get(f"/fields/{field_id}/events", headers=viewer_headers).status_code
        == 200
    )
    assert (
        client.post(
            f"/fields/{field_id}/events",
            json={"type": "irrigation", "date": day.isoformat(), "amount": 10},
            headers=viewer_headers,
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/fields/{field_id}/events/{event_id}", headers=viewer_headers
        ).status_code
        == 404
    )


def test_delete_event_rejects_cross_field_idor(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
) -> None:
    headers, field_a = owner_and_field
    field_b = client.post(
        "/fields", json={**FIELD_PAYLOAD, "name": "Other field"}, headers=headers
    ).json()["id"]
    day = min(get_demo_date(db), dt.date(2026, 3, 1))
    event_id = client.post(
        f"/fields/{field_a}/events",
        json={"type": "irrigation", "date": day.isoformat(), "amount": 15},
        headers=headers,
    ).json()["id"]

    # Attempting to delete field_a's event through field_b returns 404
    resp = client.delete(f"/fields/{field_b}/events/{event_id}", headers=headers)
    assert resp.status_code == 404
    assert db.get(FieldEvent, event_id) is not None


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "irrigation", "date": "2026-03-01", "amount": 0},
        {"type": "irrigation", "date": "2026-03-01", "amount": -5},
        {"type": "irrigation", "date": "2026-03-01", "amount": 101},
        {"type": "fertiliser", "date": "2026-03-01", "amount": 301},
        {"type": "irrigation", "date": "2025-08-31", "amount": 10},
        {"type": "irrigation", "date": "2026-03-01", "amount": 10, "unit": "mm"},
    ],
)
def test_event_validation_rejects_invalid_inputs(
    client: TestClient,
    owner_and_field: tuple[dict[str, str], int],
    payload: dict,
) -> None:
    headers, field_id = owner_and_field
    resp = client.post(f"/fields/{field_id}/events", json=payload, headers=headers)
    assert resp.status_code == 422


def test_event_after_demo_date_is_rejected(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
) -> None:
    headers, field_id = owner_and_field
    tomorrow = get_demo_date(db) + dt.timedelta(days=1)
    resp = client.post(
        f"/fields/{field_id}/events",
        json={"type": "irrigation", "date": tomorrow.isoformat(), "amount": 15},
        headers=headers,
    )
    assert resp.status_code == 422


def test_job_inputs_filters_events_by_demo_date(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
) -> None:
    headers, field_id = owner_and_field
    demo_date = get_demo_date(db)
    day = min(demo_date, dt.date(2026, 3, 10))
    field = db.get(Field, field_id)
    assert field is not None
    before_hash = current_inputs_hash(db, field, day - dt.timedelta(days=1))

    client.post(
        f"/fields/{field_id}/events",
        json={"type": "irrigation", "date": day.isoformat(), "amount": 20},
        headers=headers,
    )

    assert "events" not in job_inputs(db, field, day - dt.timedelta(days=1))
    assert current_inputs_hash(db, field, day - dt.timedelta(days=1)) == before_hash
    assert len(job_inputs(db, field, day)["events"]) == 1


def test_worker_reads_events_from_job_inputs_not_live_table(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    headers, field_id = owner_and_field
    day = min(get_demo_date(db), dt.date(2026, 3, 10))
    created = client.post(
        f"/fields/{field_id}/events",
        json={"type": "irrigation", "date": day.isoformat(), "amount": 20},
        headers=headers,
    )
    job_id = uuid.UUID(created.json()["job_id"])
    event_id = created.json()["id"]

    # Delete the event directly so the live table is empty while the old job runs
    db.delete(db.get(FieldEvent, event_id))
    db.commit()

    runs = db.scalars(select(SimulationRun).where(SimulationRun.job_id == job_id)).all()
    monkeypatch.setattr("api.jobs.worker.members", lambda *_a, **_kw: [])
    body = simulate_request(db, runs)
    assert body["events"] == [
        {"type": "irrigation", "date": day.isoformat(), "amount": 20.0, "unit": "mm"}
    ]


def test_gdpr_export_and_coowner_deletion_for_events(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
    sign_up: SignUp,
) -> None:
    owner_headers, field_id = owner_and_field
    _, co_headers = sign_up(password="coowner-test-password")
    co_id = client.get("/auth/me", headers=co_headers).json()["id"]
    db.add(FieldMember(field_id=field_id, user_id=co_id, role=FieldRole.owner))
    db.commit()

    day = min(get_demo_date(db), dt.date(2026, 3, 2))
    created = client.post(
        f"/fields/{field_id}/events",
        json={"type": "fertiliser", "date": day.isoformat(), "amount": 90},
        headers=co_headers,
    )
    event_id = created.json()["id"]

    export = client.get("/auth/me/export", headers=co_headers)
    assert export.status_code == 200
    assert [e["id"] for e in export.json()["events"]] == [event_id]

    # Deleting the co-owner anonymises created_by (SET NULL) and keeps the event
    delete_resp = client.request(
        "DELETE",
        "/auth/me",
        json={"confirm": True, "current_password": "coowner-test-password"},
        headers=co_headers,
    )
    assert delete_resp.status_code == 204, delete_resp.text

    db.expire_all()
    event = db.get(FieldEvent, event_id)
    assert event is not None
    assert event.created_by is None
    listed = client.get(f"/fields/{field_id}/events", headers=owner_headers).json()
    assert len(listed) == 1
    assert listed[0]["created_by_email"] is None


def test_event_cap_rejects_over_limit(
    client: TestClient,
    db: Session,
    owner_and_field: tuple[dict[str, str], int],
) -> None:
    from decimal import Decimal

    from api.schemas.event import MAX_EVENTS_PER_FIELD

    headers, field_id = owner_and_field
    day = min(get_demo_date(db), dt.date(2026, 3, 1))
    db.add_all(
        [
            FieldEvent(
                field_id=field_id,
                type="irrigation",
                date=day,
                amount=Decimal("10.00"),
                unit="mm",
            )
            for _ in range(MAX_EVENTS_PER_FIELD)
        ]
    )
    db.commit()

    resp = client.post(
        f"/fields/{field_id}/events",
        json={"type": "irrigation", "date": day.isoformat(), "amount": 10},
        headers=headers,
    )
    assert resp.status_code == 422
    assert "at most" in resp.json()["detail"]
