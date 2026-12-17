"""GDPR compliance tests: access/portability, rectification, erasure, retention,
and data minimization."""

import datetime as dt
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from geoalchemy2.shape import from_shape
from shapely.geometry import Polygon
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import email_verification
from api.db.models.auth_session import AuthSession
from api.db.models.field import Field
from api.db.models.field_allowed_email import FieldAllowedEmail
from api.db.models.field_join_code import FieldJoinCode
from api.db.models.field_member import FieldMember, FieldRole
from api.db.models.oauth_account import OAuthAccount
from api.db.models.user import User
from api.retention import (
    REVOKED_JOIN_CODE_RETENTION,
    UNUSED_ALLOWED_EMAIL_RETENTION,
    UNVERIFIED_ACCOUNT_RETENTION,
    purge_expired_data,
)
from api.routers.auth import hash_password, start_session, token_response

SignUp = Callable[..., tuple[str, dict[str, str]]]

PASSWORD = "correct horse battery staple"

SQUARE = Polygon(
    [
        (11.38, 55.30),
        (11.39, 55.30),
        (11.39, 55.31),
        (11.38, 55.31),
        (11.38, 55.30),
    ]
)


def make_field(db: Session, name: str, owner: User) -> Field:
    field = Field(
        name=name,
        geom=from_shape(SQUARE, srid=4326),
        area_ha=70.0,
        sowing_date=dt.date(2025, 9, 25),
    )
    db.add(field)
    db.flush()
    db.add(FieldMember(field_id=field.id, user_id=owner.id, role=FieldRole.owner))
    db.commit()
    return field


def user_by_email(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    return user


# --- Right of Access & Data Portability (Art. 15 & Art. 20) ---


def test_export_includes_profile_oauth_sessions_and_fields(
    client: TestClient, db: Session, sign_up: SignUp
) -> None:
    owner_email, owner_headers = sign_up()
    other_email, _ = sign_up()
    owner = user_by_email(db, owner_email)
    other = user_by_email(db, other_email)

    owned_field = make_field(db, "Owned wheat", owner)
    shared_field = make_field(db, "Shared wheat", other)
    db.add(
        FieldMember(field_id=shared_field.id, user_id=owner.id, role=FieldRole.viewer)
    )
    db.add(
        FieldAllowedEmail(
            field_id=owned_field.id,
            email="invitee@example.com",
            role=FieldRole.viewer,
        )
    )
    db.add(
        FieldAllowedEmail(
            field_id=shared_field.id,
            email="secret-invitee@example.com",
            role=FieldRole.viewer,
        )
    )
    db.add(OAuthAccount(user_id=owner.id, provider="google", subject="sub-123"))
    db.commit()

    response = client.get("/auth/me/export", headers=owner_headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert "attachment" in response.headers["content-disposition"]

    body = response.json()
    assert body["user"]["email"] == owner_email
    assert body["oauth_accounts"][0]["provider"] == "google"
    assert len(body["sessions"]) >= 1
    assert "refresh_token_hash" not in body["sessions"][0]

    by_name = {f["name"]: f for f in body["fields"]}
    assert set(by_name) == {"Owned wheat", "Shared wheat"}
    assert [e["email"] for e in by_name["Owned wheat"]["allowed_emails"]] == [
        "invitee@example.com"
    ]
    # Viewers must not receive another owner's invite list
    assert by_name["Shared wheat"]["allowed_emails"] is None


# --- Right to Rectification (Art. 16): PATCH /auth/email ---


def test_change_email_updates_address_resets_verification_and_sends_email(
    client: TestClient,
    db: Session,
    sign_up: SignUp,
    monkeypatch,
) -> None:
    sent: list[dict[str, str]] = []
    monkeypatch.setattr(
        email_verification,
        "send_email",
        lambda to, subject, text: (
            sent.append({"to": to, "subject": subject, "text": text}) or True
        ),
    )

    old_email, headers = sign_up(password=PASSWORD)
    sent.clear()
    new_email = f"updated-{uuid.uuid4().hex[:8]}@example.com"

    response = client.patch(
        "/auth/email",
        json={"email": new_email, "current_password": PASSWORD},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["email"] == new_email
    assert body["email_verified"] is False
    assert [m["to"] for m in sent] == [new_email]

    # Old email no longer exists
    assert db.scalar(select(User).where(User.email == old_email)) is None


def test_change_email_rejects_wrong_password_and_same_email(
    client: TestClient, sign_up: SignUp
) -> None:
    email, headers = sign_up(password=PASSWORD)

    wrong = client.patch(
        "/auth/email",
        json={"email": "new@example.com", "current_password": "wrong password 123"},
        headers=headers,
    )
    assert wrong.status_code == 400

    same = client.patch(
        "/auth/email",
        json={"email": email, "current_password": PASSWORD},
        headers=headers,
    )
    assert same.status_code == 400


def test_unverified_user_with_fields_cannot_be_taken_over_by_new_registration(
    client: TestClient, db: Session, sign_up: SignUp
) -> None:
    email, headers = sign_up(password=PASSWORD)
    user = user_by_email(db, email)
    make_field(db, "Protected field", user)
    # Simulate an old account whose email was just changed and is now unverified
    user.created_at = datetime.now(UTC) - timedelta(days=10)
    db.commit()

    new_email = f"typo-{uuid.uuid4().hex[:8]}@example.com"
    res = client.patch(
        "/auth/email",
        json={"email": new_email, "current_password": PASSWORD},
        headers=headers,
    )
    assert res.status_code == 200

    # Another person trying to register new_email must NOT take over the account
    takeover = client.post(
        "/auth/register",
        json={"email": new_email, "password": "attacker password 123"},
    )
    assert takeover.status_code == 400
    assert takeover.json()["detail"] == "Email already registered"


# --- Right to Erasure (Art. 17): deletion preview & DELETE /auth/me ---


def test_deletion_preview_lists_only_sole_owned_fields(
    client: TestClient, db: Session, sign_up: SignUp
) -> None:
    email_a, headers_a = sign_up()
    email_b, _ = sign_up()
    user_a = user_by_email(db, email_a)
    user_b = user_by_email(db, email_b)

    sole = make_field(db, "Sole field", user_a)
    co_owned = make_field(db, "Co-owned field", user_a)
    db.add(FieldMember(field_id=co_owned.id, user_id=user_b.id, role=FieldRole.owner))
    viewed = make_field(db, "Viewed field", user_b)
    db.add(FieldMember(field_id=viewed.id, user_id=user_a.id, role=FieldRole.viewer))
    db.commit()

    preview = client.get("/auth/me/deletion-preview", headers=headers_a)
    assert preview.status_code == 200, preview.text
    assert preview.json()["sole_owned_fields"] == [
        {"id": sole.id, "name": "Sole field"}
    ]


def test_delete_account_erases_user_sole_fields_and_allowed_emails(
    client: TestClient, db: Session, sign_up: SignUp
) -> None:
    email_a, headers_a = sign_up(password=PASSWORD)
    email_b, _ = sign_up(password=PASSWORD)
    user_a = user_by_email(db, email_a)
    user_b = user_by_email(db, email_b)
    user_a_id = user_a.id

    sole = make_field(db, "Sole field", user_a)
    co_owned = make_field(db, "Co-owned field", user_a)
    db.add(FieldMember(field_id=co_owned.id, user_id=user_b.id, role=FieldRole.owner))
    other_field = make_field(db, "Other field", user_b)
    db.add(
        FieldAllowedEmail(field_id=other_field.id, email=email_a, role=FieldRole.viewer)
    )
    db.commit()

    # Wrong password rejected
    bad = client.request(
        "DELETE",
        "/auth/me",
        json={"current_password": "wrong password 123", "confirm": True},
        headers=headers_a,
    )
    assert bad.status_code == 400

    # Correct password deletes account
    deleted = client.request(
        "DELETE",
        "/auth/me",
        json={"current_password": PASSWORD, "confirm": True},
        headers=headers_a,
    )
    assert deleted.status_code == 204, deleted.text

    db.expire_all()
    assert db.get(User, user_a_id) is None
    assert db.get(Field, sole.id) is None
    # Co-owned field survives with user_b still as owner
    assert db.get(Field, co_owned.id) is not None
    assert db.get(FieldMember, (co_owned.id, user_b.id)) is not None
    # User A's email was scrubbed from user B's allowed-email list
    remaining_invite = db.scalar(
        select(FieldAllowedEmail).where(
            FieldAllowedEmail.field_id == other_field.id,
            FieldAllowedEmail.email == email_a,
        )
    )
    assert remaining_invite is None

    # Access token is immediately invalid
    me = client.get("/auth/me", headers=headers_a)
    assert me.status_code == 401


def test_delete_google_only_account_requires_no_password(
    client: TestClient, db: Session
) -> None:
    email = f"google-{uuid.uuid4().hex[:8]}@example.com"
    user = User(email=email, password_hash=None, email_verified_at=datetime.now(UTC))
    db.add(user)
    db.flush()
    db.add(OAuthAccount(user_id=user.id, provider="google", subject=f"sub-{user.id}"))
    db.commit()

    auth_session, _cookie = start_session(user.id, db)
    from fastapi import Response

    token = token_response(auth_session, Response()).access_token
    headers = {"Authorization": f"Bearer {token}"}

    deleted = client.request(
        "DELETE", "/auth/me", json={"confirm": True}, headers=headers
    )
    assert deleted.status_code == 204, deleted.text
    db.expire_all()
    assert db.get(User, user.id) is None


# --- Storage Limitation (Art. 5(1)(e)): retention cleanup ---


def test_purge_expired_data_removes_only_expired_rows(db: Session) -> None:
    now = datetime.now(UTC)
    old_unverified = User(
        email=f"old-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password(PASSWORD),
        created_at=now - UNVERIFIED_ACCOUNT_RETENTION - timedelta(days=1),
    )
    fresh_unverified = User(
        email=f"fresh-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password(PASSWORD),
        created_at=now - timedelta(days=1),
    )
    verified_owner = User(
        email=f"owner-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password(PASSWORD),
        email_verified_at=now - timedelta(days=60),
        created_at=now - timedelta(days=60),
    )
    unverified_with_field = User(
        email=f"changed-{uuid.uuid4().hex[:8]}@example.com",
        password_hash=hash_password(PASSWORD),
        email_verified_at=None,
        created_at=now - UNVERIFIED_ACCOUNT_RETENTION - timedelta(days=5),
    )
    db.add_all(
        [old_unverified, fresh_unverified, verified_owner, unverified_with_field]
    )
    db.flush()

    field = make_field(db, "Retention field", verified_owner)
    db.add(
        FieldMember(
            field_id=field.id,
            user_id=unverified_with_field.id,
            role=FieldRole.viewer,
        )
    )
    old_unused_email = FieldAllowedEmail(
        field_id=field.id,
        email="stale-invite@example.com",
        role=FieldRole.viewer,
        created_at=now - UNUSED_ALLOWED_EMAIL_RETENTION - timedelta(days=1),
    )
    used_old_email = FieldAllowedEmail(
        field_id=field.id,
        email="used-invite@example.com",
        role=FieldRole.viewer,
        created_at=now - UNUSED_ALLOWED_EMAIL_RETENTION - timedelta(days=1),
        used_at=now - timedelta(days=20),
    )
    old_revoked_code = FieldJoinCode(
        field_id=field.id,
        code=f"revoked-{uuid.uuid4().hex[:8]}",
        revoked_at=now - REVOKED_JOIN_CODE_RETENTION - timedelta(days=1),
    )
    expired_session = AuthSession(
        user_id=verified_owner.id,
        refresh_token_hash="0" * 64,
        expires_at=now - timedelta(hours=1),
    )
    db.add_all([old_unused_email, used_old_email, old_revoked_code, expired_session])
    db.commit()

    old_unverified_id = old_unverified.id
    fresh_unverified_id = fresh_unverified.id
    verified_owner_id = verified_owner.id
    unverified_with_field_id = unverified_with_field.id
    old_unused_email_id = old_unused_email.id
    used_old_email_id = used_old_email.id
    old_revoked_code_id = old_revoked_code.id
    expired_session_id = expired_session.id

    summary = purge_expired_data(db, now=now)
    assert summary.unverified_users >= 1
    assert summary.unused_allowed_emails >= 1
    assert summary.revoked_join_codes >= 1
    assert summary.expired_sessions >= 1

    db.expire_all()
    assert db.get(User, old_unverified_id) is None
    assert db.get(User, fresh_unverified_id) is not None
    assert db.get(User, verified_owner_id) is not None
    # Unverified account with a field membership is protected
    assert db.get(User, unverified_with_field_id) is not None
    assert db.get(FieldAllowedEmail, old_unused_email_id) is None
    assert db.get(FieldAllowedEmail, used_old_email_id) is not None
    assert db.get(FieldJoinCode, old_revoked_code_id) is None
    assert db.get(AuthSession, expired_session_id) is None
