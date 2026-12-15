"""API tests for joining a field and for the member routes (S6-33).

They need Postgres.
"""

import datetime
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from test_fields_api import NEW_FIELD

from api.db.models.field_allowed_email import FieldAllowedEmail
from api.db.models.field_join_code import FieldJoinCode
from api.db.models.field_member import FieldMember, FieldRole
from api.routers import auth, sharing

REFUSED = "This code is not valid for your account."

Headers = dict[str, str]
Allow = Callable[..., None]


@pytest.fixture(autouse=True)
def no_dmi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routers.fields.wind_station_or_none", lambda _: None)


@pytest.fixture
def owner(sign_up: SignUp) -> Headers:
    _, headers = sign_up()
    return headers


@pytest.fixture
def field_id(client: TestClient, owner: Headers) -> int:
    response = client.post("/fields", json=NEW_FIELD, headers=owner)
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
def code(client: TestClient, owner: Headers, field_id: int) -> str:
    response = client.post(f"/fields/{field_id}/join-code", headers=owner)
    assert response.status_code == 201, response.text
    return response.json()["code"]


@pytest.fixture
def allow(client: TestClient, owner: Headers, field_id: int) -> Allow:
    """Put an email on the field's list with a role."""

    def add(email: str, role: str = "viewer") -> None:
        response = client.post(
            f"/fields/{field_id}/allowed-emails",
            json={"email": email, "role": role},
            headers=owner,
        )
        assert response.status_code == 201, response.text

    return add


def join(client: TestClient, code: str, headers: Headers) -> httpx.Response:
    return client.post("/fields/join", json={"code": code}, headers=headers)


def user_id(client: TestClient, headers: Headers) -> str:
    return client.get("/auth/me", headers=headers).json()["id"]


def joined(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str, role: str
) -> Headers:
    """A new user who joined the field with the role."""
    email, headers = sign_up()
    allow(email, role)
    response = join(client, code, headers)
    assert response.status_code == 200, response.text
    return headers


# Joining


def test_an_allowed_user_joins_with_the_role_from_the_list(
    client: TestClient,
    db: Session,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
) -> None:
    email, headers = sign_up()
    allow(email, "owner")

    response = join(client, f"  {code} ", headers)

    assert response.status_code == 200
    assert response.json() == {"field_id": field_id, "role": "owner"}
    field = client.get(f"/fields/{field_id}", headers=headers).json()
    assert field["role"] == "owner"
    row = db.scalar(select(FieldAllowedEmail).where(FieldAllowedEmail.email == email))
    assert row is not None and row.used_at is not None


def test_a_wrong_code_and_an_email_not_on_the_list_get_the_same_answer(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str
) -> None:
    email, headers = sign_up()
    allow(email)
    _, stranger = sign_up()

    wrong_code = join(client, "not-a-code", headers)
    not_listed = join(client, code, stranger)

    assert wrong_code.status_code == not_listed.status_code == 400
    assert wrong_code.json() == not_listed.json() == {"detail": REFUSED}


def test_a_used_email_cannot_join_twice(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str, field_id: int
) -> None:
    headers = joined(client, sign_up, allow, code, "viewer")
    me = user_id(client, headers)
    left = client.delete(f"/fields/{field_id}/members/{me}", headers=headers)

    again = join(client, code, headers)

    assert left.status_code == 204
    assert again.status_code == 400
    assert again.json()["detail"] == REFUSED


def test_an_existing_member_gets_200_with_the_role_they_have(
    client: TestClient, owner: Headers, code: str, field_id: int
) -> None:
    response = join(client, code, owner)

    assert response.status_code == 200
    assert response.json() == {"field_id": field_id, "role": "owner"}


def test_joining_again_keeps_the_role_and_does_not_use_the_email(
    client: TestClient,
    db: Session,
    owner: Headers,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
) -> None:
    email, headers = sign_up()
    allow(email, "viewer")
    assert join(client, code, headers).status_code == 200
    # The owner removes the used email and adds it again with another role.
    # Joining again must not use the new row up or change the role.
    client.request(
        "DELETE",
        f"/fields/{field_id}/allowed-emails",
        json={"email": email},
        headers=owner,
    )
    allow(email, "owner")

    again = join(client, code, headers)

    assert again.status_code == 200
    assert again.json() == {"field_id": field_id, "role": "viewer"}
    row = db.scalar(select(FieldAllowedEmail).where(FieldAllowedEmail.email == email))
    assert row is not None and row.used_at is None


def test_joining_again_is_not_a_failed_try(
    client: TestClient, owner: Headers, code: str
) -> None:
    for _ in range(sharing.JOIN_FAILURES_PER_USER.limit + 1):
        assert join(client, code, owner).status_code == 200

    assert sharing.JOIN_FAILURES_PER_USER.retry_after(user_id(client, owner)) is None


def test_a_join_that_loses_the_race_answers_with_the_stored_role(
    client: TestClient,
    db: Session,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another request adds the member between the check and the commit."""
    email, headers = sign_up()
    allow(email, "owner")
    me = uuid.UUID(user_id(client, headers))
    real_commit = db.commit
    raced = False

    def commit_after_the_other_request() -> None:
        nonlocal raced
        if not raced:
            raced = True
            # Hold this request's new member back, and let the other request
            # commit first: the same user with the viewer role
            mine = [row for row in db.new if isinstance(row, FieldMember)]
            for row in mine:
                db.expunge(row)
            other = FieldMember(field_id=field_id, user_id=me, role=FieldRole.viewer)
            db.add(other)
            real_commit()
            db.expunge(other)
            for row in mine:
                db.add(row)
        real_commit()

    monkeypatch.setattr(db, "commit", commit_after_the_other_request)

    response = join(client, code, headers)

    assert response.status_code == 200
    assert response.json() == {"field_id": field_id, "role": "viewer"}


def test_a_revoked_code_fails(
    client: TestClient,
    owner: Headers,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
) -> None:
    email, headers = sign_up()
    allow(email)
    client.post(f"/fields/{field_id}/join-code", headers=owner)  # Revokes `code`

    response = join(client, code, headers)

    assert response.status_code == 400
    assert response.json()["detail"] == REFUSED


def test_an_expired_code_fails(
    client: TestClient, db: Session, sign_up: SignUp, allow: Allow, code: str
) -> None:
    email, headers = sign_up()
    allow(email)
    a_minute_ago = datetime.datetime.now(datetime.UTC) - datetime.timedelta(minutes=1)
    db.execute(
        update(FieldJoinCode)
        .where(FieldJoinCode.code == code)
        .values(expires_at=a_minute_ago)
    )
    db.commit()

    response = join(client, code, headers)

    assert response.status_code == 400
    assert response.json()["detail"] == REFUSED


def test_an_unconfirmed_user_cannot_join(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str
) -> None:
    email, headers = sign_up(confirmed=False)
    allow(email)

    response = join(client, code, headers)

    assert response.status_code == 403
    assert response.json()["detail"] == "Please confirm your email address first"


def test_joining_needs_a_login(client: TestClient, code: str) -> None:
    assert client.post("/fields/join", json={"code": code}).status_code == 401


def test_too_many_wrong_codes_give_429(client: TestClient, sign_up: SignUp) -> None:
    _, headers = sign_up()
    limit = sharing.JOIN_FAILURES_PER_USER.limit

    answers = [join(client, f"guess-{n}", headers).status_code for n in range(limit)]
    blocked = join(client, "one-more", headers)

    assert answers == [400] * limit
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_a_successful_join_clears_the_failed_tries(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str
) -> None:
    email, headers = sign_up()
    allow(email)
    for n in range(sharing.JOIN_FAILURES_PER_USER.limit - 1):
        join(client, f"guess-{n}", headers)

    assert join(client, code, headers).status_code == 200
    me = user_id(client, headers)
    assert sharing.JOIN_FAILURES_PER_USER.retry_after(me) is None


def test_many_successful_joins_from_one_address_all_pass(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str
) -> None:
    """Only failed tries count per address, so a class can join together.

    All the tries come from the test client's one address within 5 minutes.
    """
    users = []
    for _ in range(sharing.JOIN_FAILURES_PER_IP.limit + 1):
        # Signing up and logging in have their own limits per address
        auth.SIGNUPS_PER_IP.reset()
        auth.LOGIN_ATTEMPTS_PER_IP.reset()
        email, headers = sign_up()
        allow(email)
        users.append(headers)

    answers = [join(client, code, headers).status_code for headers in users]

    assert answers == [200] * (sharing.JOIN_FAILURES_PER_IP.limit + 1)


def test_too_many_failed_tries_from_one_address_give_429(
    client: TestClient, sign_up: SignUp
) -> None:
    limit = sharing.JOIN_FAILURES_PER_IP.limit
    per_user = sharing.JOIN_FAILURES_PER_USER.limit
    answers = []
    headers: Headers = {}
    for n in range(limit):
        if n % per_user == 0:
            _, headers = sign_up()
        answers.append(join(client, f"guess-{n}", headers).status_code)
    _, fresh = sign_up()

    assert answers == [400] * limit
    assert join(client, "one-more", fresh).status_code == 429


# The join code


def test_the_owner_reads_the_active_code(
    client: TestClient, owner: Headers, field_id: int
) -> None:
    url = f"/fields/{field_id}/join-code"
    before = client.get(url, headers=owner)
    code = client.post(url, headers=owner).json()["code"]

    after = client.get(url, headers=owner)

    assert before.status_code == 200 and before.json() is None
    assert after.json()["code"] == code


# Members


def test_any_member_lists_the_members(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str, field_id: int
) -> None:
    email, headers = sign_up()
    allow(email)
    join(client, code, headers)

    response = client.get(f"/fields/{field_id}/members", headers=headers)

    assert response.status_code == 200
    members = response.json()
    assert [m["role"] for m in members] == ["owner", "viewer"]
    assert members[1]["email"] == email
    assert set(members[1]) == {"user_id", "email", "role", "joined_at"}


def test_a_stranger_gets_404_on_the_member_routes(
    client: TestClient, owner: Headers, sign_up: SignUp, field_id: int
) -> None:
    _, stranger = sign_up()
    owner_id = user_id(client, owner)

    listed = client.get(f"/fields/{field_id}/members", headers=stranger)
    removed = client.delete(f"/fields/{field_id}/members/{owner_id}", headers=stranger)

    assert listed.status_code == removed.status_code == 404


def test_a_viewer_leaves_the_field(
    client: TestClient, sign_up: SignUp, allow: Allow, code: str, field_id: int
) -> None:
    headers = joined(client, sign_up, allow, code, "viewer")

    response = client.delete(
        f"/fields/{field_id}/members/{user_id(client, headers)}", headers=headers
    )

    assert response.status_code == 204
    assert client.get(f"/fields/{field_id}", headers=headers).status_code == 404


def test_a_viewer_cannot_remove_someone_else(
    client: TestClient,
    owner: Headers,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
) -> None:
    viewer = joined(client, sign_up, allow, code, "viewer")

    response = client.delete(
        f"/fields/{field_id}/members/{user_id(client, owner)}", headers=viewer
    )

    assert response.status_code == 403


def test_the_owner_removes_a_viewer(
    client: TestClient,
    owner: Headers,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
) -> None:
    viewer = joined(client, sign_up, allow, code, "viewer")

    response = client.delete(
        f"/fields/{field_id}/members/{user_id(client, viewer)}", headers=owner
    )
    members = client.get(f"/fields/{field_id}/members", headers=owner).json()

    assert response.status_code == 204
    assert [m["role"] for m in members] == ["owner"]


def test_removing_someone_who_is_no_member_gives_404(
    client: TestClient, owner: Headers, sign_up: SignUp, field_id: int
) -> None:
    _, stranger = sign_up()

    response = client.delete(
        f"/fields/{field_id}/members/{user_id(client, stranger)}", headers=owner
    )

    assert response.status_code == 404


def test_a_caller_removed_before_the_lock_gets_404(
    client: TestClient,
    db: Session,
    owner: Headers,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another owner removes the caller between the role check and the lock."""
    second = joined(client, sign_up, allow, code, "owner")
    viewer = joined(client, sign_up, allow, code, "viewer")
    second_id = uuid.UUID(user_id(client, second))
    viewer_id = user_id(client, viewer)
    real_require_role = sharing.require_role

    def require_role_then_lose_it(*args: Any, **kwargs: Any) -> Any:
        result = real_require_role(*args, **kwargs)
        db.execute(
            delete(FieldMember).where(
                FieldMember.field_id == field_id, FieldMember.user_id == second_id
            )
        )
        return result

    monkeypatch.setattr(sharing, "require_role", require_role_then_lose_it)

    response = client.delete(f"/fields/{field_id}/members/{viewer_id}", headers=second)
    monkeypatch.undo()
    members = client.get(f"/fields/{field_id}/members", headers=owner).json()

    assert response.status_code == 404
    assert [m["role"] for m in members] == ["owner", "viewer"]


def test_a_caller_made_viewer_before_the_lock_gets_403(
    client: TestClient,
    db: Session,
    owner: Headers,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    second = joined(client, sign_up, allow, code, "owner")
    second_id = uuid.UUID(user_id(client, second))
    owner_id = user_id(client, owner)
    real_require_role = sharing.require_role

    def require_role_then_demote(*args: Any, **kwargs: Any) -> Any:
        result = real_require_role(*args, **kwargs)
        db.execute(
            update(FieldMember)
            .where(FieldMember.field_id == field_id, FieldMember.user_id == second_id)
            .values(role=FieldRole.viewer)
        )
        return result

    monkeypatch.setattr(sharing, "require_role", require_role_then_demote)

    response = client.delete(f"/fields/{field_id}/members/{owner_id}", headers=second)

    assert response.status_code == 403


def test_the_last_owner_cannot_leave(
    client: TestClient, owner: Headers, field_id: int
) -> None:
    response = client.delete(
        f"/fields/{field_id}/members/{user_id(client, owner)}", headers=owner
    )

    assert response.status_code == 409
    assert "at least one owner" in response.json()["detail"]


def test_an_owner_can_leave_when_another_owner_stays(
    client: TestClient,
    owner: Headers,
    sign_up: SignUp,
    allow: Allow,
    code: str,
    field_id: int,
) -> None:
    second = joined(client, sign_up, allow, code, "owner")

    first_leaves = client.delete(
        f"/fields/{field_id}/members/{user_id(client, owner)}", headers=owner
    )
    last_leaves = client.delete(
        f"/fields/{field_id}/members/{user_id(client, second)}", headers=second
    )

    assert first_leaves.status_code == 204
    assert last_leaves.status_code == 409
