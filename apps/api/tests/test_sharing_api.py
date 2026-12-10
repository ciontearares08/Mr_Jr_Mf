"""API tests for the owner routes of field sharing (S6-32). They need Postgres."""

import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_fields_api import NEW_FIELD

from api.db.models.field_join_code import FieldJoinCode
from api.db.models.field_member import FieldMember, FieldRole


@pytest.fixture(autouse=True)
def no_dmi(monkeypatch: pytest.MonkeyPatch) -> None:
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


@pytest.fixture
def viewer(
    client: TestClient, db: Session, field_id: int, sign_up: SignUp
) -> dict[str, str]:
    _, headers = sign_up()
    user_id = client.get("/auth/me", headers=headers).json()["id"]
    db.add(FieldMember(field_id=field_id, user_id=user_id, role=FieldRole.viewer))
    db.commit()
    return headers


def test_a_new_code_revokes_the_old_one(
    client: TestClient, db: Session, owner: dict[str, str], field_id: int
) -> None:
    first = client.post(f"/fields/{field_id}/join-code", headers=owner)
    second = client.post(f"/fields/{field_id}/join-code", headers=owner)

    assert first.status_code == second.status_code == 201
    assert first.json()["code"] != second.json()["code"]
    codes = {c.code: c.revoked_at for c in db.scalars(select(FieldJoinCode))}
    assert codes[first.json()["code"]] is not None
    assert codes[second.json()["code"]] is None


def test_a_viewer_gets_403_on_every_route(
    client: TestClient, field_id: int, viewer: dict[str, str]
) -> None:
    base = f"/fields/{field_id}"
    body = {"email": "a@example.com", "role": "viewer"}

    responses = [
        client.post(f"{base}/join-code", headers=viewer),
        client.get(f"{base}/allowed-emails", headers=viewer),
        client.post(f"{base}/allowed-emails", json=body, headers=viewer),
        client.request("DELETE", f"{base}/allowed-emails", json=body, headers=viewer),
    ]

    assert [r.status_code for r in responses] == [403, 403, 403, 403]


def test_a_stranger_gets_404(
    client: TestClient, field_id: int, sign_up: SignUp
) -> None:
    _, stranger = sign_up()

    response = client.post(f"/fields/{field_id}/join-code", headers=stranger)

    assert response.status_code == 404


def test_the_owner_adds_lists_and_removes_an_email(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    url = f"/fields/{field_id}/allowed-emails"

    added = client.post(
        url, json={"email": "Anna@Example.com", "role": "viewer"}, headers=owner
    )
    listed = client.get(url, headers=owner).json()
    removed = client.request(
        "DELETE",
        url,
        json={"email": "anna@example.com", "role": "viewer"},
        headers=owner,
    )
    after = client.get(url, headers=owner).json()

    assert added.status_code == 201
    assert listed == [{"email": "anna@example.com", "role": "viewer", "used_at": None}]
    assert removed.status_code == 204
    assert after == []


def test_the_same_email_twice_gives_409(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    url = f"/fields/{field_id}/allowed-emails"
    body = {"email": "anna@example.com", "role": "viewer"}
    client.post(url, json=body, headers=owner)

    response = client.post(url, json=body, headers=owner)

    assert response.status_code == 409


def test_removing_an_unknown_email_gives_404(
    client: TestClient, owner: dict[str, str], field_id: int
) -> None:
    response = client.request(
        "DELETE",
        f"/fields/{field_id}/allowed-emails",
        json={"email": "nobody@example.com"},
        headers=owner,
    )

    assert response.status_code == 404
