"""API tests for creating and reading fields. They need the Postgres database."""

import datetime

import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.db.models.field_member import FieldMember, FieldRole
from api.db.models.simulation import SimulationRun

SQUARE = [
    [10.38, 55.40],
    [10.40, 55.40],
    [10.40, 55.41],
    [10.38, 55.41],
    [10.38, 55.40],
]
NEW_FIELD = {
    "name": "North field",
    "geometry": {"type": "Polygon", "coordinates": [SQUARE]},
    "sowing_window": {"start": "2026-09-15", "end": "2026-10-05"},
}


@pytest.fixture(autouse=True)
def no_dmi(monkeypatch: pytest.MonkeyPatch) -> None:
    # The tests block the network. The station lookup has its own tests.
    monkeypatch.setattr("api.routers.fields.wind_station_or_none", lambda _: None)


@pytest.fixture
def owner(sign_up: SignUp) -> dict[str, str]:
    _, headers = sign_up()
    return headers


@pytest.fixture
def field_id(client: TestClient, owner: dict[str, str]) -> int:
    response = client.post("/fields", json=NEW_FIELD, headers=owner)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_an_unconfirmed_user_cannot_create_a_field(
    client: TestClient, db: Session, sign_up: SignUp
) -> None:
    # Registering takes over an account nobody confirmed within 24 hours, so
    # such an account must have no fields to hand over (S9-04)
    _, unconfirmed = sign_up(confirmed=False)

    response = client.post("/fields", json=NEW_FIELD, headers=unconfirmed)

    assert response.status_code == 403
    assert response.json()["detail"] == "Please confirm your email address first"
    assert client.get("/fields", headers=unconfirmed).json() == []


def test_the_creator_is_the_owner(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    fields = client.get("/fields", headers=owner).json()

    assert [(field["id"], field["role"]) for field in fields] == [(field_id, "owner")]


def test_the_owner_reads_the_field_back(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    field = client.get(f"/fields/{field_id}", headers=owner).json()

    assert field["name"] == NEW_FIELD["name"]
    assert field["geometry"]["coordinates"] == [SQUARE]
    assert field["sowing_window"] == NEW_FIELD["sowing_window"]
    assert field["sowing_date"] is None
    assert field["area_ha"] > 0


def test_a_viewer_can_read_the_field(
    client: TestClient, db: Session, field_id: int, sign_up: SignUp
) -> None:
    _, viewer = sign_up()
    viewer_id = client.get("/auth/me", headers=viewer).json()["id"]
    db.add(FieldMember(field_id=field_id, user_id=viewer_id, role=FieldRole.viewer))
    db.commit()

    response = client.get(f"/fields/{field_id}", headers=viewer)

    assert response.status_code == 200
    assert response.json()["role"] == "viewer"


def test_a_stranger_gets_404(
    client: TestClient, field_id: int, sign_up: SignUp
) -> None:
    _, stranger = sign_up()

    assert client.get(f"/fields/{field_id}", headers=stranger).status_code == 404
    assert client.get("/fields", headers=stranger).json() == []


def test_a_missing_field_looks_like_a_hidden_one(
    client: TestClient, owner: dict[str, str]
) -> None:
    response = client.get("/fields/999999", headers=owner)

    assert response.status_code == 404
    assert response.json() == {"detail": "Field not found"}


def test_fields_need_a_login(client: TestClient) -> None:
    assert client.get("/fields").status_code == 401
    assert client.post("/fields", json=NEW_FIELD).status_code == 401


def test_the_database_rejects_a_date_and_a_window(db: Session, field_id: int) -> None:
    field = db.get_one(Field, field_id)
    field.sowing_date = datetime.date(2026, 9, 20)
    with pytest.raises(IntegrityError, match="ck_fields_sowing_date_or_window"):
        db.flush()


def test_the_owner_can_update_field_name_and_sowing_date(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    response = client.patch(
        f"/fields/{field_id}",
        json={"name": "South field", "sowing_date": "2026-09-20"},
        headers=owner,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "South field"
    assert body["sowing_date"] == "2026-09-20"
    assert body["sowing_window"] is None
    assert body["role"] == "owner"


def runs_of(db: Session, field_id: int) -> set[str]:
    hashes = db.scalars(
        select(SimulationRun.inputs_hash).where(SimulationRun.field_id == field_id)
    )
    return set(hashes)


def test_a_new_sowing_date_queues_a_new_job(
    client: TestClient, db: Session, owner: dict[str, str], field_id: int
) -> None:
    before = runs_of(db, field_id)

    response = client.patch(
        f"/fields/{field_id}", json={"sowing_date": "2026-09-20"}, headers=owner
    )

    assert response.status_code == 200
    db.expire_all()
    after = runs_of(db, field_id)
    assert after - before, "no new job"


def test_a_new_name_queues_no_job(
    client: TestClient, db: Session, owner: dict[str, str], field_id: int
) -> None:
    before = runs_of(db, field_id)

    response = client.patch(
        f"/fields/{field_id}", json={"name": "South field"}, headers=owner
    )

    assert response.status_code == 200
    db.expire_all()
    assert runs_of(db, field_id) == before


def test_patch_rejects_a_null_name_with_422(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    response = client.patch(f"/fields/{field_id}", json={"name": None}, headers=owner)

    assert response.status_code == 422


def test_the_owner_can_switch_back_to_sowing_window(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    client.patch(
        f"/fields/{field_id}",
        json={"sowing_date": "2026-09-20"},
        headers=owner,
    )
    response = client.patch(
        f"/fields/{field_id}",
        json={"sowing_window": {"start": "2026-10-01", "end": "2026-10-15"}},
        headers=owner,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["sowing_window"] == {"start": "2026-10-01", "end": "2026-10-15"}
    assert body["sowing_date"] is None


def test_a_viewer_cannot_update_the_field(
    client: TestClient, db: Session, field_id: int, sign_up: SignUp
) -> None:
    _, viewer = sign_up()
    viewer_id = client.get("/auth/me", headers=viewer).json()["id"]
    db.add(FieldMember(field_id=field_id, user_id=viewer_id, role=FieldRole.viewer))
    db.commit()

    response = client.patch(
        f"/fields/{field_id}",
        json={"name": "Viewer edit"},
        headers=viewer,
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Field not found"}
    assert db.get_one(Field, field_id).name == NEW_FIELD["name"]


def test_a_stranger_cannot_update_the_field(
    client: TestClient, db: Session, field_id: int, sign_up: SignUp
) -> None:
    _, stranger = sign_up()

    response = client.patch(
        f"/fields/{field_id}",
        json={"name": "Stranger edit"},
        headers=stranger,
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Field not found"}
    assert db.get_one(Field, field_id).name == NEW_FIELD["name"]


def test_patch_rejects_both_sowing_date_and_window_with_422(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    response = client.patch(
        f"/fields/{field_id}",
        json={
            "sowing_date": "2026-09-20",
            "sowing_window": {"start": "2026-09-15", "end": "2026-10-05"},
        },
        headers=owner,
    )

    assert response.status_code == 422


def test_patch_rejects_geometry_or_extra_fields_with_422(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    response = client.patch(
        f"/fields/{field_id}",
        json={"geometry": {"type": "Polygon", "coordinates": [SQUARE]}},
        headers=owner,
    )

    assert response.status_code == 422


def test_the_owner_can_delete_the_field_and_cascade_members(
    client: TestClient,
    db: Session,
    owner: dict[str, str],
    field_id: int,
    sign_up: SignUp,
) -> None:
    _, viewer = sign_up()
    viewer_id = client.get("/auth/me", headers=viewer).json()["id"]
    db.add(FieldMember(field_id=field_id, user_id=viewer_id, role=FieldRole.viewer))
    db.commit()

    response = client.delete(f"/fields/{field_id}", headers=owner)

    assert response.status_code == 204
    assert db.get(Field, field_id) is None
    assert (
        db.execute(select(FieldMember).where(FieldMember.field_id == field_id)).all()
        == []
    )


def test_a_viewer_cannot_delete_the_field(
    client: TestClient, db: Session, field_id: int, sign_up: SignUp
) -> None:
    _, viewer = sign_up()
    viewer_id = client.get("/auth/me", headers=viewer).json()["id"]
    db.add(FieldMember(field_id=field_id, user_id=viewer_id, role=FieldRole.viewer))
    db.commit()

    response = client.delete(f"/fields/{field_id}", headers=viewer)

    assert response.status_code == 404
    assert db.get(Field, field_id) is not None


def test_a_stranger_cannot_delete_the_field(
    client: TestClient, db: Session, field_id: int, sign_up: SignUp
) -> None:
    _, stranger = sign_up()

    response = client.delete(f"/fields/{field_id}", headers=stranger)

    assert response.status_code == 404
    assert db.get(Field, field_id) is not None
