"""The two "Sign in with Google" routes, with Google replaced by a fake.

The tests never reach Google: the fake stands in for Authlib's client and
returns the claims of an ID token that Authlib would have checked.
"""

import uuid
from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.responses import RedirectResponse

from api import google_login
from api.db.demo_seed import upsert_demo_user
from api.db.session import get_db
from api.main import app
from api.routers import auth

APP_URL = "http://app.test"


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """Like the shared client, but on https so the Secure refresh cookie is sent."""
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.clear()


class FakeGoogle:
    """Answers like Authlib's Google client, without the network."""

    def __init__(self) -> None:
        self.claims: dict[str, object] = {
            "sub": uuid.uuid4().hex,
            "email": f"{uuid.uuid4().hex[:12]}@example.com",
            "email_verified": True,
        }
        self.error: Exception | None = None

    async def authorize_redirect(
        self, request: object, redirect_uri: str, **params: str
    ):
        query = "&".join(f"{key}={value}" for key, value in params.items())
        return RedirectResponse(
            f"https://accounts.google.com/o/oauth2/v2/auth?redirect_uri={redirect_uri}&{query}"
        )

    async def authorize_access_token(self, request: object) -> dict[str, object]:
        if self.error is not None:
            raise self.error
        return {"access_token": "x", "userinfo": self.claims}


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    """Turn Google sign-in on, with the fake in place of Google."""
    fake = FakeGoogle()
    monkeypatch.setattr(google_login, "GOOGLE_ENABLED", True)
    monkeypatch.setattr(google_login, "APP_URL", APP_URL)
    # On the test client's own address, like the one address on the cloud
    monkeypatch.setattr(
        google_login, "GOOGLE_REDIRECT_URI", "https://testserver/auth/google/callback"
    )
    monkeypatch.setattr(google_login, "oauth", SimpleNamespace(google=fake))
    return fake


def callback(client: TestClient):
    return client.get("/auth/google/callback?code=c&state=s", follow_redirects=False)


@pytest.mark.parametrize("path", ["/auth/google/login", "/auth/google/callback"])
def test_the_routes_are_off_without_a_client_id(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setattr(google_login, "GOOGLE_ENABLED", False)

    assert client.get(path, follow_redirects=False).status_code == 404


@pytest.mark.parametrize("enabled", [True, False])
def test_providers_says_whether_google_is_on(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    monkeypatch.setattr(google_login, "GOOGLE_ENABLED", enabled)

    response = client.get("/auth/providers")

    assert response.status_code == 200
    assert response.json() == {"google": enabled}


def test_login_sends_the_browser_to_google(
    client: TestClient, google: FakeGoogle
) -> None:
    response = client.get("/auth/google/login", follow_redirects=False)

    assert response.status_code in (302, 307)
    assert response.headers["location"].startswith("https://accounts.google.com/")
    assert "prompt=select_account" in response.headers["location"]


def test_login_on_another_address_continues_on_the_callback_address(
    client: TestClient, google: FakeGoogle
) -> None:
    other = TestClient(app, base_url="https://agri-api-x-lz.a.run.app")

    response = other.get("/auth/google/login", follow_redirects=False)

    assert response.status_code == 303
    assert (
        response.headers["location"] == "https://testserver/auth/google/login?moved=1"
    )
    # Continuing there goes to Google, with the sign-in cookie on that address
    moved = client.get(response.headers["location"], follow_redirects=False)
    assert moved.headers["location"].startswith("https://accounts.google.com/")


def test_a_moved_login_goes_to_google_even_on_another_address(
    client: TestClient, google: FakeGoogle
) -> None:
    # If a proxy ever changed the address, there is no endless loop
    other = TestClient(app, base_url="https://agri-api-x-lz.a.run.app")

    response = other.get("/auth/google/login?moved=1", follow_redirects=False)

    assert response.headers["location"].startswith("https://accounts.google.com/")


def test_the_login_uri_is_on_the_callback_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        google_login,
        "GOOGLE_REDIRECT_URI",
        "https://agri-api-1.europe-north1.run.app/api/auth/google/callback",
    )

    assert (
        google_login.login_uri()
        == "https://agri-api-1.europe-north1.run.app/api/auth/google/login"
    )
    assert google_login.on_callback_address("AGRI-API-1.europe-north1.run.app")
    assert not google_login.on_callback_address("agri-api-x-lz.a.run.app")


def test_login_is_rate_limited(client: TestClient, google: FakeGoogle) -> None:
    for _ in range(30):
        client.get("/auth/google/login", follow_redirects=False)

    response = client.get("/auth/google/login", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"{APP_URL}/login?error=google"


def test_google_clicks_do_not_use_up_the_password_login_limit(
    client: TestClient, google: FakeGoogle
) -> None:
    for _ in range(31):
        client.get("/auth/google/login", follow_redirects=False)

    assert auth.LOGIN_ATTEMPTS_PER_IP.retry_after("testclient") is None


def test_login_goes_back_to_the_login_page_when_google_is_unreachable(
    client: TestClient, google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unreachable(*args: object, **kwargs: object) -> None:
        raise OSError("Google's discovery document could not be loaded")

    monkeypatch.setattr(google, "authorize_redirect", unreachable)

    response = client.get("/auth/google/login", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"{APP_URL}/login?error=google"


def test_callback_signs_in_and_goes_to_the_app(
    client: TestClient, google: FakeGoogle
) -> None:
    response = callback(client)

    assert response.status_code == 303
    assert response.headers["location"] == f"{APP_URL}/login/google"
    assert response.headers["cache-control"] == "no-store"
    assert auth.REFRESH_COOKIE_NAME in client.cookies
    # The web app gets its access token from the cookie, as after a reload
    refreshed = client.post("/auth/refresh")
    assert refreshed.status_code == 200, refreshed.text
    token = refreshed.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["email"] == google.claims["email"]


def test_callback_ends_the_session_of_the_old_cookie(
    client: TestClient, google: FakeGoogle
) -> None:
    callback(client)
    old_cookie = client.cookies[auth.REFRESH_COOKIE_NAME]

    callback(client)

    assert client.cookies[auth.REFRESH_COOKIE_NAME] != old_cookie
    client.cookies.clear()
    client.cookies.set(auth.REFRESH_COOKIE_NAME, old_cookie)
    assert client.post("/auth/refresh").status_code == 401


@pytest.mark.parametrize("problem", ["cancelled", "unverified email", "no userinfo"])
def test_a_failed_callback_signs_nobody_in(
    client: TestClient, google: FakeGoogle, problem: str
) -> None:
    if problem == "cancelled":
        # What Authlib raises when Google sends back ?error=access_denied
        google.error = RuntimeError("access_denied")
    elif problem == "unverified email":
        google.claims["email_verified"] = False
    else:
        google.claims = {}

    response = callback(client)

    assert response.status_code == 303
    assert response.headers["location"] == f"{APP_URL}/login?error=google"
    assert auth.REFRESH_COOKIE_NAME not in client.cookies


# USERS WITHOUT A PASSWORD (Google only)
def google_user_headers(client: TestClient) -> dict[str, str]:
    """Sign in a new Google-only user and return their auth headers."""
    callback(client)
    token = client.post("/auth/refresh").json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_me_says_whether_the_user_has_a_password(
    client: TestClient, google: FakeGoogle
) -> None:
    headers = google_user_headers(client)

    assert client.get("/auth/me", headers=headers).json()["has_password"] is False


def test_a_google_only_user_cannot_log_in_with_a_password(
    client: TestClient, google: FakeGoogle
) -> None:
    callback(client)

    response = client.post(
        "/auth/token",
        data={"username": google.claims["email"], "password": "any password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password"


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/auth/email", {"email": "new@example.com", "current_password": "x"}),
        (
            "/auth/password",
            {"current_password": "x", "new_password": "a new long password"},
        ),
    ],
)
def test_a_google_only_user_cannot_change_email_or_password(
    client: TestClient, google: FakeGoogle, path: str, body: dict[str, str]
) -> None:
    headers = google_user_headers(client)

    response = client.patch(path, json=body, headers=headers)

    assert response.status_code == 400
    assert "Google" in response.json()["detail"]


def test_the_demo_seed_gives_a_google_only_user_its_password(
    client: TestClient, google: FakeGoogle, db: Session
) -> None:
    callback(client)

    user = upsert_demo_user(db, str(google.claims["email"]), "the demo password")

    assert user.has_password
    assert auth.verify_password("the demo password", user.password_hash)
