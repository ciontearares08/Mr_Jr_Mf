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
from typing import Any
from urllib.parse import urlsplit

from authlib.integrations.starlette_client import OAuth
from email_validator import EmailNotValidError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.db.models.auth_session import AuthSession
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
            # Only who the user is: no access to their Google data
            "scope": "openid email profile",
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
       the Google account is linked to them, after they lose their password,
       their sessions and any other Google link.
    3. Otherwise a new user without a password.

    Registering does not prove that someone owns the address, so the user in
    step 2 may be an account that someone else made in the Google user's name.
    Linking it as it is would let that person keep reading everything the
    Google user adds, with the password and the sessions they already have.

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
        raise GoogleLoginError(f"Not a valid email: {e}") from e

    user = linked_user(subject, db)
    if user is not None:
        return user

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, password_hash=None)
        db.add(user)
    else:
        # Google has checked that this person owns the address, so the account
        # becomes theirs alone. A real owner who had a password signs in with
        # Google from now on.
        user.password_hash = None
        db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        # Whoever made the account could have linked their own Google account
        # first and then changed the email to this address
        db.execute(delete(OAuthAccount).where(OAuthAccount.user_id == user.id))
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
