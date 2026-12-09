"""API tests for authentication routes. They need the Postgres database."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from api.db.models.auth_session import AuthSession
from api.db.session import get_db
from api.main import app
from api.routers import auth
from api.routers.auth import JWT_ALGORITHM, JWT_ISSUER, JWT_SECRET_KEY

PASSWORD = "correct horse battery staple"
NEW_PASSWORD = "another long passphrase"


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """Like the shared client, but on https so the Secure refresh cookie is sent.

    The shared sign_up fixture also uses this client in this module.
    """
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.clear()


@pytest.fixture
def email() -> str:
    return f"{uuid.uuid4().hex}@example.com"


def register(client: TestClient, email: str) -> httpx.Response:
    return client.post("/auth/register", json={"email": email, "password": PASSWORD})


def login(client: TestClient, email: str, password: str = PASSWORD) -> httpx.Response:
    return client.post("/auth/token", data={"username": email, "password": password})


def bearer(token_response: httpx.Response) -> dict[str, str]:
    assert token_response.status_code == 200, token_response.text
    return {"Authorization": f"Bearer {token_response.json()['access_token']}"}


def other_device(client: TestClient) -> TestClient:
    """A second client with its own cookie jar, like another browser."""
    return TestClient(app, base_url=str(client.base_url))


def use_refresh_cookie(client: TestClient, value: str) -> None:
    client.cookies.clear()
    client.cookies.set(auth.REFRESH_COOKIE_NAME, value)


def forged_token(secret: str, audience: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(uuid.uuid4()),
        "sid": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(hours=1),
        "iss": JWT_ISSUER,
        "aud": audience,
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


# REGISTER
def test_register_user(client: TestClient, email: str) -> None:
    """Registering a new user returns 201 with the email and an id, but no password."""
    response = register(client, email)

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == email
    assert "id" in data
    assert "password" not in data
    assert "password_hash" not in data


def test_register_duplicate_email_fails(client: TestClient, email: str) -> None:
    """Registering the same email twice returns 400."""
    assert register(client, email).status_code == 201

    response = register(client, email)

    assert response.status_code == 400
    assert response.json()["detail"] == "Email already registered"


def test_register_duplicate_email_ignores_case(client: TestClient, email: str) -> None:
    """Emails are case-insensitive: the same address in upper case is a duplicate."""
    assert register(client, email).status_code == 201

    response = register(client, email.upper())

    assert response.status_code == 400
    assert response.json()["detail"] == "Email already registered"


# LOGIN
def test_login_user(client: TestClient, sign_up: SignUp, email: str) -> None:
    """Logging in with the right password returns 200 and a bearer token."""
    sign_up(email, PASSWORD)

    response = login(client, email)

    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 15 * 60
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{auth.REFRESH_COOKIE_NAME}=")
    assert "HttpOnly" in cookie
    assert "Path=/auth" in cookie
    assert "Secure" in cookie


def test_login_ignores_email_case(
    client: TestClient, sign_up: SignUp, email: str
) -> None:
    """Logging in with the email in upper case still works."""
    sign_up(email, PASSWORD)

    assert login(client, email.upper()).status_code == 200


def test_login_wrong_password_fails(
    client: TestClient, sign_up: SignUp, email: str
) -> None:
    """Logging in with the wrong password returns 401."""
    sign_up(email, PASSWORD)

    assert login(client, email, "wrongpassword").status_code == 401


@pytest.mark.parametrize("username", ["nobody@example.com", "not-an-email"])
def test_login_unknown_or_invalid_email_fails(
    client: TestClient, username: str
) -> None:
    """Logging in as an unknown or invalid email returns 401, like a wrong password."""
    response = login(client, username)

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


def test_login_deletes_expired_sessions_of_all_users(
    client: TestClient, sign_up: SignUp, db: Session
) -> None:
    """Every sign-in deletes the expired sessions, also those of other users."""
    sign_up()
    old_session_id = uuid.UUID(
        client.cookies[auth.REFRESH_COOKIE_NAME].partition(".")[0]
    )
    old_session = db.get(AuthSession, old_session_id)
    assert old_session is not None
    old_session.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    sign_up()

    db.expire_all()
    assert db.get(AuthSession, old_session_id) is None


# ME
def test_refresh_deletes_expired_sessions_of_all_users(
    client: TestClient, sign_up: SignUp, email: str, db: Session
) -> None:
    """A refresh also deletes expired sessions, so they do not wait for a sign-in."""
    sign_up()
    old_session_id = uuid.UUID(
        client.cookies[auth.REFRESH_COOKIE_NAME].partition(".")[0]
    )
    # A second user, signed in on another device, keeps refreshing
    other = other_device(client)
    register(other, email)
    login(other, email)
    old_session = db.get(AuthSession, old_session_id)
    assert old_session is not None
    old_session.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()

    response = other.post("/auth/refresh")

    assert response.status_code == 200, response.text
    db.expire_all()
    assert db.get(AuthSession, old_session_id) is None


def test_get_current_user_me(client: TestClient, sign_up: SignUp) -> None:
    """GET /auth/me with a valid token returns 200 and the user's profile."""
    email, headers = sign_up()

    response = client.get("/auth/me", headers=headers)

    assert response.status_code == 200
    data = response.json()
    assert data["email"] == email
    assert "id" in data


def test_get_current_user_me_without_token_fails(client: TestClient) -> None:
    """GET /auth/me without a token returns 401 and asks for a bearer token."""
    response = client.get("/auth/me")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        forged_token("a-wrong-secret-that-is-at-least-32-bytes", "agriculture-web"),
        forged_token(JWT_SECRET_KEY, "some-other-app"),
        forged_token(JWT_SECRET_KEY, "agriculture-web"),
    ],
    ids=["garbage", "wrong-secret", "wrong-audience", "unknown-session"],
)
def test_get_current_user_me_with_bad_token_fails(
    client: TestClient, token: str
) -> None:
    """GET /auth/me with a malformed, forged or unknown token returns 401."""
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_get_current_user_me_with_expired_token_fails(
    client: TestClient, sign_up: SignUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GET /auth/me with an expired access token returns 401."""
    monkeypatch.setattr(auth, "ACCESS_TOKEN_LIFETIME", timedelta(seconds=-1))
    _, headers = sign_up()

    assert client.get("/auth/me", headers=headers).status_code == 401


# REFRESH
def test_refresh_gives_a_working_access_token_and_a_new_cookie(
    client: TestClient, sign_up: SignUp
) -> None:
    """POST /auth/refresh with the cookie returns a new access token and cookie."""
    email, _ = sign_up()
    old_cookie = client.cookies[auth.REFRESH_COOKIE_NAME]

    response = client.post("/auth/refresh")

    assert response.status_code == 200, response.text
    assert client.cookies[auth.REFRESH_COOKIE_NAME] != old_cookie
    assert client.get("/auth/me", headers=bearer(response)).json()["email"] == email


@pytest.mark.parametrize(
    "cookie",
    [None, "not-a-session.secret", f"{uuid.uuid4()}.secret"],
    ids=["missing", "malformed", "unknown-session"],
)
def test_refresh_with_bad_cookie_fails(client: TestClient, cookie: str | None) -> None:
    """POST /auth/refresh without a valid cookie returns 401."""
    if cookie is not None:
        use_refresh_cookie(client, cookie)

    assert client.post("/auth/refresh").status_code == 401


def test_reused_refresh_token_ends_the_session(
    client: TestClient, sign_up: SignUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An old refresh token after the grace period ends the whole session."""
    monkeypatch.setattr(auth, "REFRESH_REUSE_GRACE", timedelta(0))
    _, headers = sign_up()
    stolen = client.cookies[auth.REFRESH_COOKIE_NAME]
    client.post("/auth/refresh")
    current = client.cookies[auth.REFRESH_COOKIE_NAME]

    use_refresh_cookie(client, stolen)
    response = client.post("/auth/refresh")

    assert response.status_code == 401
    assert 'refresh_token=""' in response.headers["set-cookie"]
    # The whole session is gone, for the thief and the real device alike
    use_refresh_cookie(client, current)
    assert client.post("/auth/refresh").status_code == 401
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_just_replaced_refresh_token_gets_a_new_cookie(
    client: TestClient, sign_up: SignUp
) -> None:
    """A refresh with the token that was just replaced works and sets a new cookie.

    This happens when two tabs refresh at once, or when a refresh response got lost.
    """
    sign_up()
    shared = client.cookies[auth.REFRESH_COOKIE_NAME]
    client.post("/auth/refresh")

    # The second request sent the cookie from before the first refresh
    use_refresh_cookie(client, shared)
    response = client.post("/auth/refresh")

    assert response.status_code == 200, response.text
    newest = response.cookies[auth.REFRESH_COOKIE_NAME]
    assert newest != shared
    use_refresh_cookie(client, newest)
    assert client.post("/auth/refresh").status_code == 200


def test_wrong_refresh_secret_does_not_end_the_session(
    client: TestClient, sign_up: SignUp
) -> None:
    """A cookie with a real session ID but a wrong secret fails, and nothing else."""
    _, headers = sign_up()
    cookie = client.cookies[auth.REFRESH_COOKIE_NAME]
    session_id = cookie.partition(".")[0]

    use_refresh_cookie(client, f"{session_id}.guessed-secret")
    assert client.post("/auth/refresh").status_code == 401

    assert client.get("/auth/me", headers=headers).status_code == 200
    use_refresh_cookie(client, cookie)
    assert client.post("/auth/refresh").status_code == 200


def test_login_again_ends_the_session_of_the_old_cookie(
    client: TestClient, sign_up: SignUp
) -> None:
    """Signing in again on the same browser ends the session that it replaces."""
    email, old_headers = sign_up()
    old_cookie = client.cookies[auth.REFRESH_COOKIE_NAME]

    new_headers = bearer(login(client, email))

    assert client.get("/auth/me", headers=old_headers).status_code == 401
    assert client.get("/auth/me", headers=new_headers).status_code == 200
    use_refresh_cookie(client, old_cookie)
    assert client.post("/auth/refresh").status_code == 401


# LOGOUT
def test_logout_revokes_only_the_current_session(
    client: TestClient, sign_up: SignUp
) -> None:
    """POST /auth/logout ends its own session and clears the cookie.

    The user's other sessions still work.
    """
    email, headers = sign_up()
    cookie = client.cookies[auth.REFRESH_COOKIE_NAME]
    other_headers = bearer(login(other_device(client), email))

    response = client.post("/auth/logout", headers=headers)

    assert response.status_code == 204
    assert 'refresh_token=""' in response.headers["set-cookie"]
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.get("/auth/me", headers=other_headers).status_code == 200
    use_refresh_cookie(client, cookie)
    assert client.post("/auth/refresh").status_code == 401


@pytest.mark.parametrize("route", ["/auth/logout", "/auth/logout-all"])
def test_logout_with_only_the_refresh_cookie(
    client: TestClient,
    sign_up: SignUp,
    monkeypatch: pytest.MonkeyPatch,
    route: str,
) -> None:
    """Sign-out works with the refresh cookie after the access token expired."""
    monkeypatch.setattr(auth, "ACCESS_TOKEN_LIFETIME", timedelta(seconds=-1))
    _, expired_headers = sign_up()
    cookie = client.cookies[auth.REFRESH_COOKIE_NAME]

    assert client.post(route, headers=expired_headers).status_code == 204

    use_refresh_cookie(client, cookie)
    assert client.post("/auth/refresh").status_code == 401


def test_logout_with_a_wrong_refresh_secret_fails(
    client: TestClient, sign_up: SignUp
) -> None:
    """Sign-out with only a session ID and a wrong secret returns 401."""
    _, headers = sign_up()
    session_id = client.cookies[auth.REFRESH_COOKIE_NAME].partition(".")[0]

    use_refresh_cookie(client, f"{session_id}.guessed-secret")
    assert client.post("/auth/logout").status_code == 401

    assert client.get("/auth/me", headers=headers).status_code == 200


def test_logout_all_revokes_every_token(client: TestClient, sign_up: SignUp) -> None:
    """POST /auth/logout-all revokes every token of the user."""
    email, headers = sign_up()
    other_headers = bearer(login(other_device(client), email))

    assert client.post("/auth/logout-all", headers=headers).status_code == 204

    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.get("/auth/me", headers=other_headers).status_code == 401


# CHANGE PASSWORD
def test_change_password(client: TestClient, sign_up: SignUp) -> None:
    """A password change keeps the current token, revokes others, and swaps passwords."""
    email, headers = sign_up(password=PASSWORD)
    other_headers = bearer(login(other_device(client), email))

    response = client.patch(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers=headers,
    )

    assert response.status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 200
    assert client.get("/auth/me", headers=other_headers).status_code == 401
    assert login(client, email, PASSWORD).status_code == 401
    assert login(client, email, NEW_PASSWORD).status_code == 200


def test_change_password_wrong_current_password_fails(
    client: TestClient, sign_up: SignUp
) -> None:
    """A password change with the wrong current password returns 400."""
    email, headers = sign_up(password=PASSWORD)

    response = client.patch(
        "/auth/password",
        json={"current_password": "wrongpassword", "new_password": NEW_PASSWORD},
        headers=headers,
    )

    assert response.status_code == 400
    assert client.get("/auth/me", headers=headers).status_code == 200
    assert login(client, email, PASSWORD).status_code == 200


def test_change_password_to_same_password_fails(
    client: TestClient, sign_up: SignUp
) -> None:
    """A password change to the current password returns 400 and signs nothing out."""
    _, headers = sign_up(password=PASSWORD)

    response = client.patch(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": PASSWORD},
        headers=headers,
    )

    assert response.status_code == 400
    assert client.get("/auth/me", headers=headers).status_code == 200


# CHANGE EMAIL
def test_change_email(client: TestClient, sign_up: SignUp, email: str) -> None:
    """An email change returns the new email, and the user logs in with it."""
    old_email, headers = sign_up(password=PASSWORD)

    response = client.patch(
        "/auth/email",
        json={"email": email, "current_password": PASSWORD},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["email"] == email
    assert login(client, email).status_code == 200
    assert login(client, old_email).status_code == 401


def test_change_email_to_taken_email_fails(client: TestClient, sign_up: SignUp) -> None:
    """An email change to another user's email returns 400 and keeps the old email."""
    taken_email, _ = sign_up()
    email, headers = sign_up(password=PASSWORD)

    response = client.patch(
        "/auth/email",
        json={"email": taken_email, "current_password": PASSWORD},
        headers=headers,
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Email already registered"
    assert client.get("/auth/me", headers=headers).json()["email"] == email


def test_change_email_wrong_current_password_fails(
    client: TestClient, sign_up: SignUp, email: str
) -> None:
    """An email change with the wrong current password returns 400."""
    _, headers = sign_up()

    response = client.patch(
        "/auth/email",
        json={"email": email, "current_password": "wrongpassword"},
        headers=headers,
    )

    assert response.status_code == 400


# Rate limits (S4-36 follow-up 10)


def test_too_many_wrong_passwords_block_the_email(
    client: TestClient, email: str
) -> None:
    register(client, email)
    for _ in range(auth.LOGIN_FAILURES_PER_EMAIL.limit):
        assert login(client, email, "wrong password!!").status_code == 401

    blocked = login(client, email)  # even the right password waits now

    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    assert blocked.json()["detail"].startswith("Too many attempts.")


def test_failures_count_per_email_whatever_its_case(
    client: TestClient, email: str
) -> None:
    register(client, email)
    for _ in range(auth.LOGIN_FAILURES_PER_EMAIL.limit):
        login(client, email.upper(), "wrong password!!")

    assert login(client, email).status_code == 429


def test_a_successful_login_clears_the_failures(client: TestClient, email: str) -> None:
    register(client, email)
    for _ in range(auth.LOGIN_FAILURES_PER_EMAIL.limit - 1):
        login(client, email, "wrong password!!")
    assert login(client, email).status_code == 200

    for _ in range(auth.LOGIN_FAILURES_PER_EMAIL.limit - 1):
        assert login(client, email, "wrong password!!").status_code == 401
    assert login(client, email).status_code == 200


def test_too_many_logins_from_one_address_are_blocked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(auth.LOGIN_ATTEMPTS_PER_IP, "limit", 3)
    for number in range(3):
        assert login(client, f"nobody{number}@example.com").status_code == 401

    assert login(client, "nobody3@example.com").status_code == 429


def test_a_forged_forwarded_address_does_not_dodge_the_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cloud Run adds the real address after what the caller sent."""
    monkeypatch.setattr(auth.LOGIN_ATTEMPTS_PER_IP, "limit", 3)

    def login_as(number: int) -> httpx.Response:
        return client.post(
            "/auth/token",
            data={"username": f"nobody{number}@example.com", "password": PASSWORD},
            headers={"X-Forwarded-For": f"10.0.0.{number}, 203.0.113.7"},
        )

    for number in range(3):
        assert login_as(number).status_code == 401

    assert login_as(3).status_code == 429


def test_too_many_sign_ups_from_one_address_are_blocked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(auth.SIGNUPS_PER_IP, "limit", 2)
    assert register(client, f"{uuid.uuid4().hex}@example.com").status_code == 201
    assert register(client, f"{uuid.uuid4().hex}@example.com").status_code == 201

    response = register(client, f"{uuid.uuid4().hex}@example.com")

    assert response.status_code == 429
    assert "Retry-After" in response.headers
