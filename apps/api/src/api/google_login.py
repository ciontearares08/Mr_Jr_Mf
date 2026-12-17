"""Settings and the client for "Sign in with Google" (OpenID Connect).

Google sign-in is on only when GOOGLE_CLIENT_ID is set. Without it the Google
routes answer 404 and the frontend hides the button, so local dev and CI work
without any Google setup.

Authlib does the protocol: the state value (against CSRF), PKCE, the nonce,
fetching Google's keys and checking the ID token. It keeps those values
between the redirect to Google and the callback in a short-lived, signed
session cookie (Starlette's SessionMiddleware, added in main.py).
"""

import os
import secrets
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth
from email_validator import EmailNotValidError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.db.models.auth_session import AuthSession
from api.db.models.field_member import FieldMember
from api.db.models.oauth_account import OAuthAccount
from api.db.models.user import User
from api.schemas.user import normalize_email

# Google's discovery document: its endpoints and the keys it signs ID tokens with
GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_ENABLED = bool(GOOGLE_CLIENT_ID)

if GOOGLE_ENABLED:
    # With Google on, every one of these must be set. A KeyError at start is
    # clearer than a sign-in that fails later.
    GOOGLE_CLIENT_SECRET = os.environ["GOOGLE_CLIENT_SECRET"]
    # Exactly as registered in the OAuth client in the Cloud console, e.g.
    # https://<site>/api/auth/google/callback on the cloud and
    # http://localhost:8000/auth/google/callback locally
    GOOGLE_REDIRECT_URI = os.environ["GOOGLE_REDIRECT_URI"]
    if not GOOGLE_REDIRECT_URI.endswith("/auth/google/callback"):
        raise RuntimeError(
            "GOOGLE_REDIRECT_URI must end in /auth/google/callback, "
            f"not {GOOGLE_REDIRECT_URI!r}"
        )
    # Where the browser goes after the callback: the web app's address,
    # without a trailing slash (http://localhost:5173 locally)
    APP_URL = os.environ["APP_URL"].rstrip("/")
    # Signs the short-lived cookie that holds state, nonce and the PKCE
    # verifier. Must be the same on every instance, so not random.
    SESSION_SECRET_KEY = os.environ["SESSION_SECRET_KEY"]
else:
    GOOGLE_CLIENT_SECRET = ""
    GOOGLE_REDIRECT_URI = ""
    APP_URL = ""
    # Nothing is stored in the session without Google, so any key will do
    SESSION_SECRET_KEY = secrets.token_hex(32)


def on_callback_address(netloc: str) -> bool:
    """True when the request came to the address that Google sends back to.

    A Cloud Run service answers on two addresses, but Google only sends the
    browser back to the one in GOOGLE_REDIRECT_URI. The sign-in cookie is only
    sent back to the address that set it, so a sign-in must start there too.
    """
    return netloc.lower() == urlsplit(GOOGLE_REDIRECT_URI).netloc.lower()


def login_uri() -> str:
    """The login route on the address of GOOGLE_REDIRECT_URI."""
    return GOOGLE_REDIRECT_URI.removesuffix("/callback") + "/login"


# The session cookie only lives for one sign-in
SESSION_MAX_AGE_SECONDS = 10 * 60
SESSION_COOKIE_NAME = "google_login"

oauth = OAuth()
if GOOGLE_ENABLED:
    oauth.register(
        name="google",
        server_metadata_url=GOOGLE_METADATA_URL,
        client_id=GOOGLE_CLIENT_ID,
        client_secret=GOOGLE_CLIENT_SECRET,
        client_kwargs={
            # Data minimization (GDPR Art. 5(1)(c)): only openid and email,
            # never profile (name, photo) or other Google data
            "scope": "openid email",
            # PKCE, so a stolen authorization code is useless on its own
            "code_challenge_method": "S256",
        },
    )

GOOGLE = "google"


class GoogleLoginError(Exception):
    """Google's answer cannot sign anyone in. The message is only for the log."""


def user_for_google(claims: Mapping[str, Any], db: Session) -> User:
    """Find, link or create the user for a checked Google ID token.

    1. A Google account seen before: its user, found by Google's "sub".
    2. Otherwise a user with the same email (who signed up with a password):
       the Google account is linked to them. If they never confirmed the
       address, they lose the password and their sessions first.
    3. Otherwise a new user without a password.

    Google has checked the address, so the user counts as confirmed (S9-04).

    Only an email that Google has verified is trusted. Otherwise anyone could
    make a Google account with someone else's email and take over their user.
    """
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise GoogleLoginError("The ID token has no sub")
    if claims.get("email_verified") is not True:
        raise GoogleLoginError("Google has not verified the email")
    try:
        email = normalize_email(str(claims.get("email") or ""))
    except EmailNotValidError as e:
        raise GoogleLoginError("ID token email is not valid") from e

    user = linked_user(subject, db)
    if user is not None:
        return user

    now = datetime.now(UTC)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, password_hash=None, email_verified_at=now)
        db.add(user)
    elif user.email_verified_at is None:
        # Never hand over an account that already belongs to fields (e.g. a
        # user who changed their email to a typo and has not confirmed yet).
        has_fields = db.scalar(
            select(FieldMember.field_id).where(FieldMember.user_id == user.id).limit(1)
        )
        if has_fields is not None:
            raise GoogleLoginError(
                "Cannot link Google to an unverified account with fields"
            )
        # Someone registered this address with a password but never confirmed
        # it (S9-04). The Google user owns the address, so it may be someone
        # else's account made in their name. Take the account away from
        # whoever knows the password: remove the password and end every
        # session, then link. Linking without this would let the person who
        # registered keep reading everything the Google user adds.
        # A real owner who never opened the link also loses the password this
        # way. They still sign in with Google.
        user.password_hash = None
        db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        # Also any Google link, so nobody else keeps a way in
        db.execute(delete(OAuthAccount).where(OAuthAccount.user_id == user.id))
        user.email_verified_at = now
    # A confirmed password user proved they own the address, the same one that
    # Google checked, so linking gives nobody new access
    db.add(OAuthAccount(user=user, provider=GOOGLE, subject=subject))
    try:
        db.commit()
    except IntegrityError:
        # Two sign-ins with the same new Google account at the same moment:
        # the other one created the user and the link first, so use those
        db.rollback()
        user = linked_user(subject, db)
        if user is None:
            raise
    return user


def linked_user(subject: str, db: Session) -> User | None:
    return db.scalar(
        select(User)
        .join(OAuthAccount, OAuthAccount.user_id == User.id)
        .where(OAuthAccount.provider == GOOGLE, OAuthAccount.subject == subject)
    )
