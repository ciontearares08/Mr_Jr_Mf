"""Confirming the email address at registration (S9-04)."""

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api import mailer
from api.auth import email_verification
from api.db.models.auth_session import AuthSession
from api.db.models.user import User
from api.google_login import user_for_google
from api.routers.auth import get_verified_user, hash_password

PASSWORD = "correct horse battery staple"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Every email the API sends in the test, instead of sending it."""
    sent: list[dict[str, str]] = []

    def fake_send(to: str, subject: str, text: str) -> bool:
        sent.append({"to": to, "subject": subject, "text": text})
        return True

    monkeypatch.setattr(email_verification, "send_email", fake_send)
    return sent


def new_email() -> str:
    return f"{uuid.uuid4().hex[:12]}@example.com"


def register(client: TestClient, email: str) -> dict[str, str]:
    """Register and log in, and return the auth headers."""
    response = client.post(
        "/auth/register", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 201, response.text
    token = client.post("/auth/token", data={"username": email, "password": PASSWORD})
    assert token.status_code == 200, token.text
    return {"Authorization": f"Bearer {token.json()['access_token']}"}


def link_in(email: dict[str, str]) -> str:
    return next(
        line for line in email["text"].splitlines() if "/auth/verify-email?" in line
    )


def open_link(client: TestClient, link: str) -> str:
    """Open the link like a browser and return the result the page shows."""
    parts = urlsplit(link)
    response = client.get(f"{parts.path}?{parts.query}", follow_redirects=False)
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    assert location.startswith(f"{email_verification.APP_URL}/email-verified?")
    return parse_qs(urlsplit(location).query)["result"][0]


def is_verified(client: TestClient, headers: dict[str, str]) -> bool:
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    return me.json()["email_verified"]


def test_registering_sends_a_link_that_confirms_the_email(
    client: TestClient, outbox: list[dict[str, str]]
) -> None:
    email = new_email()
    headers = register(client, email)

    assert not is_verified(client, headers)
    assert [mail["to"] for mail in outbox] == [email]
    link = link_in(outbox[0])
    assert link.startswith(f"{email_verification.PUBLIC_API_URL}/auth/verify-email?")

    assert open_link(client, link) == "ok"
    assert is_verified(client, headers)
    # A second click, or a mail scanner that opened it first, changes nothing
    assert open_link(client, link) == "ok"


def test_an_expired_link_does_not_confirm(client: TestClient, db: Session) -> None:
    user = User(email=new_email(), password_hash=hash_password(PASSWORD))
    db.add(user)
    db.commit()
    yesterday = (
        datetime.now(UTC) - email_verification.TOKEN_LIFETIME - timedelta(minutes=1)
    )
    token = email_verification.make_token(user, now=yesterday)

    assert open_link(client, f"/auth/verify-email?token={token}") == "expired"
    db.refresh(user)
    assert user.email_verified_at is None


@pytest.mark.parametrize("token", ["not-a-token", "a.b.c", ""])
def test_a_broken_link_does_not_confirm(client: TestClient, token: str) -> None:
    assert open_link(client, f"/auth/verify-email?token={token}") == "invalid"


def test_an_access_token_is_not_a_confirmation_token(client: TestClient) -> None:
    headers = register(client, new_email())
    access_token = headers["Authorization"].removeprefix("Bearer ")

    assert open_link(client, f"/auth/verify-email?token={access_token}") == "invalid"
    assert not is_verified(client, headers)


def test_a_confirmation_token_is_not_an_access_token(
    client: TestClient, db: Session
) -> None:
    user = User(email=new_email(), password_hash=hash_password(PASSWORD))
    db.add(user)
    db.commit()
    token = email_verification.make_token(user)

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert me.status_code == 401


def test_a_new_email_needs_a_new_confirmation(
    client: TestClient, outbox: list[dict[str, str]]
) -> None:
    headers = register(client, new_email())
    old_link = link_in(outbox[0])
    assert open_link(client, old_link) == "ok"

    new_address = new_email()
    changed = client.patch(
        "/auth/email",
        json={"email": new_address, "current_password": PASSWORD},
        headers=headers,
    )

    assert changed.status_code == 200, changed.text
    assert changed.json()["email_verified"] is False
    assert outbox[-1]["to"] == new_address
    # The link to the old address holds the old address, so it does nothing now
    assert open_link(client, old_link) == "invalid"
    assert not is_verified(client, headers)
    assert open_link(client, link_in(outbox[-1])) == "ok"
    assert is_verified(client, headers)


def test_saving_the_same_email_keeps_it_confirmed(
    client: TestClient, outbox: list[dict[str, str]]
) -> None:
    email = new_email()
    headers = register(client, email)
    open_link(client, link_in(outbox[0]))

    same = client.patch(
        "/auth/email",
        json={"email": email.upper(), "current_password": PASSWORD},
        headers=headers,
    )

    assert same.status_code == 200, same.text
    assert same.json()["email_verified"] is True
    assert len(outbox) == 1


def test_resend_sends_a_new_link_a_few_times_per_hour(
    client: TestClient, outbox: list[dict[str, str]]
) -> None:
    headers = register(client, new_email())

    for _ in range(3):
        resent = client.post("/auth/verify-email/resend", headers=headers)
        assert resent.status_code == 204, resent.text
    blocked = client.post("/auth/verify-email/resend", headers=headers)

    assert blocked.status_code == 429
    assert len(outbox) == 4  # registration and three resends
    assert open_link(client, link_in(outbox[-1])) == "ok"


def test_resend_after_confirming_is_refused(
    client: TestClient, outbox: list[dict[str, str]]
) -> None:
    headers = register(client, new_email())
    open_link(client, link_in(outbox[0]))

    resent = client.post("/auth/verify-email/resend", headers=headers)

    assert resent.status_code == 409
    assert len(outbox) == 1


def test_resend_needs_a_signed_in_user(client: TestClient) -> None:
    assert client.post("/auth/verify-email/resend").status_code == 401


def test_registration_works_when_the_email_cannot_be_sent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(email_verification, "send_email", lambda *args: False)

    headers = register(client, new_email())

    assert not is_verified(client, headers)


def test_only_a_confirmed_user_passes_verified_user() -> None:
    user = User(email=new_email(), password_hash=None)

    with pytest.raises(HTTPException) as refused:
        get_verified_user(user)
    assert refused.value.status_code == 403

    user.email_verified_at = datetime.now(UTC)
    assert get_verified_user(user) is user


def test_without_smtp_nothing_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mailer, "EMAIL_ENABLED", False)

    assert mailer.send_email("someone@example.com", "Subject", "Text") is False


# Sign in with Google


def google_claims(email: str) -> dict[str, object]:
    return {"sub": uuid.uuid4().hex, "email": email, "email_verified": True}


def sessions_of(user: User, db: Session) -> int:
    return db.scalar(
        select(func.count())
        .select_from(AuthSession)
        .where(AuthSession.user_id == user.id)
    )


def test_a_new_google_user_is_confirmed(db: Session) -> None:
    user = user_for_google(google_claims(new_email()), db)

    assert user.email_verified


def test_google_takes_an_unconfirmed_account_from_whoever_registered_it(
    client: TestClient, db: Session, outbox: list[dict[str, str]]
) -> None:
    # Someone registers the victim's address with their own password, and
    # never gets the confirmation email, because it goes to the victim
    victim = new_email()
    attacker_headers = register(client, victim)
    attacker_user = db.scalar(select(User).where(User.email == victim))
    assert sessions_of(attacker_user, db) == 1

    # The victim signs in with Google
    user = user_for_google(google_claims(victim), db)

    assert user.id == attacker_user.id
    assert user.email_verified
    assert user.password_hash is None
    assert sessions_of(user, db) == 0
    assert client.get("/auth/me", headers=attacker_headers).status_code == 401
    login = client.post("/auth/token", data={"username": victim, "password": PASSWORD})
    assert login.status_code == 401


def test_google_keeps_the_password_of_a_confirmed_account(
    client: TestClient, db: Session, outbox: list[dict[str, str]]
) -> None:
    email = new_email()
    headers = register(client, email)
    open_link(client, link_in(outbox[0]))

    user = user_for_google(google_claims(email), db)

    assert user.password_hash is not None
    assert client.get("/auth/me", headers=headers).status_code == 200


def test_google_removes_an_earlier_google_link_of_an_unconfirmed_account(
    client: TestClient, db: Session, outbox: list[dict[str, str]]
) -> None:
    # The attacker links their own Google account, so the account is
    # confirmed, then changes the email to the victim's address
    attacker_claims = google_claims(new_email())
    attacker = user_for_google(attacker_claims, db)
    attacker.password_hash = hash_password(PASSWORD)
    db.commit()
    login = client.post(
        "/auth/token", data={"username": attacker.email, "password": PASSWORD}
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    victim = new_email()
    changed = client.patch(
        "/auth/email",
        json={"email": victim, "current_password": PASSWORD},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text

    # The victim signs in with Google and gets the account
    user = user_for_google(google_claims(victim), db)
    assert user.id == attacker.id

    # The attacker's Google account no longer leads into it
    again = user_for_google(attacker_claims, db)
    assert again.id != user.id


def test_changing_the_email_counts_against_the_email_limit(
    client: TestClient, outbox: list[dict[str, str]]
) -> None:
    headers = register(client, new_email())

    for _ in range(3):
        changed = client.patch(
            "/auth/email",
            json={"email": new_email(), "current_password": PASSWORD},
            headers=headers,
        )
        assert changed.status_code == 200, changed.text
    blocked = client.patch(
        "/auth/email",
        json={"email": new_email(), "current_password": PASSWORD},
        headers=headers,
    )

    assert blocked.status_code == 429
    assert len(outbox) == 4  # registration and three changes


def test_an_email_that_raises_is_logged_not_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mailer, "EMAIL_ENABLED", True)
    monkeypatch.setattr(mailer, "MAIL_FROM", "Wheat App <a@example.com>\n")

    assert mailer.send_email("someone@example.com", "Subject", "Text") is False


# Registering an address whose account nobody confirmed


def age_account(db: Session, email: str, days: int) -> User:
    user = db.scalar(select(User).where(User.email == email))
    user.created_at = datetime.now(UTC) - timedelta(days=days)
    db.commit()
    return user


def test_registering_takes_over_an_abandoned_account(
    client: TestClient, db: Session, outbox: list[dict[str, str]]
) -> None:
    email = new_email()
    squatter_headers = register(client, email)
    squatter = age_account(db, email, days=2)

    new_password = "the real owner's password"
    response = client.post(
        "/auth/register", json={"email": email, "password": new_password}
    )

    assert response.status_code == 201, response.text
    assert response.json()["id"] == str(squatter.id)
    assert response.json()["email_verified"] is False
    assert [mail["to"] for mail in outbox] == [email, email]
    # The squatter is out: no session and no password
    assert client.get("/auth/me", headers=squatter_headers).status_code == 401
    old = client.post("/auth/token", data={"username": email, "password": PASSWORD})
    assert old.status_code == 401
    new = client.post("/auth/token", data={"username": email, "password": new_password})
    assert new.status_code == 200


def test_registering_does_not_take_over_a_new_unconfirmed_account(
    client: TestClient, outbox: list[dict[str, str]]
) -> None:
    email = new_email()
    register(client, email)

    again = client.post(
        "/auth/register", json={"email": email, "password": "another password!"}
    )

    assert again.status_code == 400
    assert again.json()["detail"] == "Email already registered"


def test_registering_does_not_take_over_a_confirmed_account(
    client: TestClient, db: Session, outbox: list[dict[str, str]]
) -> None:
    email = new_email()
    register(client, email)
    open_link(client, link_in(outbox[0]))
    age_account(db, email, days=30)

    again = client.post(
        "/auth/register", json={"email": email, "password": "another password!"}
    )

    assert again.status_code == 400
