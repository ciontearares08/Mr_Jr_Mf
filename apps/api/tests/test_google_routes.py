"""The two "Sign in with Google" routes, with Google replaced by a fake.

The tests never reach Google: the fake stands in for Authlib's client and
returns the claims of an ID token that Authlib would have checked.
"""

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.responses import RedirectResponse

from api import google_login
from api.routers import auth

APP_URL = "http://app.test"


class FakeGoogle:
    """Answers like Authlib's Google client, without the network."""

    def __init__(self) -> None:
        self.claims: dict[str, object] = {
            "sub": uuid.uuid4().hex,
            "email": f"{uuid.uuid4().hex[:12]}@example.com",
            "email_verified": True,
        }
        self.error: Exception | None = None

    async def authorize_redirect(self, request: object, redirect_uri: str):
        return RedirectResponse(
            f"https://accounts.google.com/o/oauth2/v2/auth?redirect_uri={redirect_uri}"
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
    monkeypatch.setattr(google_login, "GOOGLE_REDIRECT_URI", "http://cb.test")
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


def test_login_sends_the_browser_to_google(
    client: TestClient, google: FakeGoogle
) -> None:
    response = client.get("/auth/google/login", follow_redirects=False)

    assert response.status_code in (302, 307)
    assert response.headers["location"].startswith(
        "https://accounts.google.com/")


def test_login_has_the_password_login_limit(
    client: TestClient, google: FakeGoogle
) -> None:
    for _ in range(30):
        client.get("/auth/google/login", follow_redirects=False)

    response = client.get("/auth/google/login", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == f"{APP_URL}/login?error=google"


def test_callback_signs_in_and_goes_to_the_app(
    client: TestClient, google: FakeGoogle
) -> None:
    response = callback(client)

    assert response.status_code == 303
    assert response.headers["location"] == f"{APP_URL}/fields"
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
