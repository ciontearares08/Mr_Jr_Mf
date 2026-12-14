"""Finding, linking and creating users for "Sign in with Google"."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db.models.auth_session import AuthSession
from api.db.models.oauth_account import OAuthAccount
from api.db.models.user import User
from api.google_login import GoogleLoginError, user_for_google
from api.routers.auth import hash_password, start_session


def google_claims(**changes: object) -> dict[str, object]:
    """The claims of a checked Google ID token, for a new Google account."""
    claims: dict[str, object] = {
        "sub": uuid.uuid4().hex,
        "email": f"{uuid.uuid4().hex[:12]}@example.com",
        "email_verified": True,
    }
    claims.update(changes)
    return claims


def links_of(user: User, db: Session) -> int:
    return db.scalar(
        select(func.count())
        .select_from(OAuthAccount)
        .where(OAuthAccount.user_id == user.id)
    )


def test_a_new_google_account_makes_a_user_without_password(db: Session) -> None:
    claims = google_claims()

    user = user_for_google(claims, db)

    assert user.email == claims["email"]
    assert user.password_hash is None
    assert links_of(user, db) == 1


def test_the_same_google_account_finds_the_same_user(db: Session) -> None:
    claims = google_claims()
    first = user_for_google(claims, db)

    second = user_for_google(claims, db)

    assert second.id == first.id
    assert links_of(first, db) == 1


def sessions_of(user: User, db: Session) -> int:
    return db.scalar(
        select(func.count())
        .select_from(AuthSession)
        .where(AuthSession.user_id == user.id)
    )


def test_a_password_user_with_the_same_email_gets_linked(db: Session) -> None:
    email = f"{uuid.uuid4().hex[:12]}@example.com"
    password_user = User(
        email=email,
        password_hash=hash_password("a long password"),
        email_verified_at=datetime.now(UTC),
    )
    db.add(password_user)
    db.commit()

    user = user_for_google(google_claims(email=email), db)

    # Same account, so the fields stay
    assert user.id == password_user.id
    assert links_of(user, db) == 1


def test_linking_takes_the_account_from_whoever_registered_the_email(
    db: Session,
) -> None:
    # Someone registers the victim's address with their own password, signs
    # in, and links their own Google account before changing the email
    email = f"{uuid.uuid4().hex[:12]}@example.com"
    registered = User(email=email, password_hash=hash_password("attacker password"))
    db.add(registered)
    db.commit()
    start_session(registered.id, db)
    db.add(OAuthAccount(user=registered, provider="google", subject="attacker-sub"))
    db.commit()

    # The owner of the address signs in with Google
    user = user_for_google(google_claims(email=email, sub="owner-sub"), db)

    assert user.id == registered.id
    # The password, the sessions and the other Google link no longer get in
    assert user.password_hash is None
    assert sessions_of(user, db) == 0
    subjects = db.scalars(
        select(OAuthAccount.subject).where(OAuthAccount.user_id == user.id)
    ).all()
    assert subjects == ["owner-sub"]


def test_the_email_case_does_not_matter(db: Session) -> None:
    email = f"{uuid.uuid4().hex[:12]}@example.com"
    password_user = User(email=email, password_hash=hash_password("a long password"))
    db.add(password_user)
    db.commit()

    user = user_for_google(google_claims(email=email.upper()), db)

    assert user.id == password_user.id


def test_the_link_holds_after_the_email_changes(db: Session) -> None:
    claims = google_claims()
    user = user_for_google(claims, db)
    user.email = f"{uuid.uuid4().hex[:12]}@example.com"
    db.commit()

    # Google still sends the old email, but the sub is the same
    assert user_for_google(claims, db).id == user.id


@pytest.mark.parametrize("verified", [False, None, "true"])
def test_an_unverified_email_is_refused(db: Session, verified: object) -> None:
    email = f"{uuid.uuid4().hex[:12]}@example.com"
    password_user = User(email=email, password_hash=hash_password("a long password"))
    db.add(password_user)
    db.commit()

    with pytest.raises(GoogleLoginError, match="verified"):
        user_for_google(google_claims(email=email, email_verified=verified), db)

    assert links_of(password_user, db) == 0


@pytest.mark.parametrize(
    "changes",
    [{"sub": ""}, {"sub": None}, {"email": ""}, {"email": "not an email"}],
)
def test_a_token_without_sub_or_email_is_refused(
    db: Session, changes: dict[str, object]
) -> None:
    with pytest.raises(GoogleLoginError):
        user_for_google(google_claims(**changes), db)
