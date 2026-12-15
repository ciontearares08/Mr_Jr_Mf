import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from api import mailer
from api.db.models.user import User
from api.db.session import engine, get_db
from api.main import app
from api.routers import auth, sharing


@pytest.fixture(autouse=True)
def fresh_rate_limits() -> None:
    """Every test starts with empty login, sign-up and join counts.

    The test client always calls from the same address, so the counts of
    earlier tests would otherwise add up and give 429 in later ones.
    """
    for limiter in (
        auth.LOGIN_FAILURES_PER_EMAIL,
        auth.LOGIN_ATTEMPTS_PER_IP,
        auth.SIGNUPS_PER_IP,
        auth.GOOGLE_LOGINS_PER_IP,
        auth.VERIFY_EMAILS_PER_USER,
        sharing.JOIN_FAILURES_PER_USER,
        sharing.JOIN_ATTEMPTS_PER_IP,
    ):
        limiter.reset()


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never send email, even when the developer's .env has the SMTP
    settings (main.py loads .env). Tests that check the emails use the outbox
    fixture in test_email_verification.py."""
    monkeypatch.setattr(mailer, "EMAIL_ENABLED", False)
    monkeypatch.setattr(mailer, "LOG_EMAILS", False)


@pytest.fixture
def db() -> Iterator[Session]:
    """A database session that undoes everything after the test.

    The routes call commit(). With "create_savepoint" each commit only closes a
    savepoint, and the outer transaction rolls all of it back at the end.
    """
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """An API client that uses the test session for every request."""
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def vcr_config() -> dict:
    """How pytest-recording records and replays DMI cassettes."""
    return {
        # The parameters download in parallel, so we match each request by
        # its URL and query and not by the order it arrives in.
        "match_on": ["method", "scheme", "host", "port", "path", "query"],
        # Stores the body as plain JSON text instead of gzip bytes.
        "decode_compressed_response": True,
        # A test can fetch the same month twice.
        "allow_playback_repeats": True,
    }


SignUp = Callable[..., tuple[str, dict[str, str]]]


@pytest.fixture
def sign_up(client: TestClient, db: Session) -> SignUp:
    """Register a new user, log in, and return (email, auth_headers).

    The user is confirmed, as if they opened the link in the email, because
    most routes need that (creating a field). confirmed=False leaves them
    unconfirmed.
    """

    def sign_up_user(
        email: str | None = None,
        password: str = "correct horse battery staple",
        confirmed: bool = True,
    ) -> tuple[str, dict[str, str]]:
        email = email or f"{uuid.uuid4().hex}@example.com"
        register = client.post(
            "/auth/register", json={"email": email, "password": password}
        )
        assert register.status_code == 201, register.text
        if confirmed:
            db.execute(
                update(User)
                .where(User.id == uuid.UUID(register.json()["id"]))
                .values(email_verified_at=datetime.now(UTC))
            )
            db.commit()
        token = client.post(
            "/auth/token", data={"username": email, "password": password}
        )
        assert token.status_code == 200, token.text
        return email, {"Authorization": f"Bearer {token.json()['access_token']}"}

    return sign_up_user
