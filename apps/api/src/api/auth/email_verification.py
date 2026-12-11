"""Confirm that a user owns their email address (S9-04).

At registration, and after an email change, the API sends a link to the
address. The link holds a signed token (a JWT) with the user's id and the
address, and it expires after 24 hours. Opening it sets users.email_verified_at.
The token needs no table: it is checked by its signature, and confirming twice
changes nothing.

The token holds the address it was sent to. When the user changes their email,
an older link no longer matches and does nothing, so only the new address can
be confirmed.

Joining a field checks the user's email against the owner's list (S6-33), so
that route must only let confirmed users in (VerifiedUser in routers/auth.py).
A user who signs in with Google is confirmed at once, because Google has
checked the address.
"""

import os
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import jwt
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError
from sqlalchemy.orm import Session

from api.db.models.user import User
from api.mailer import send_email

TOKEN_LIFETIME = timedelta(hours=24)
# The same key as the access tokens, but another audience, so neither token
# works in place of the other
JWT_SECRET_KEY = os.environ["JWT_SECRET_KEY"]
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "agriculture-api"
JWT_AUDIENCE = "agriculture-verify-email"

# The web app, where the browser goes after the link: http://localhost:5173
# locally, the site's address on the cloud. No trailing slash.
APP_URL = os.environ.get("APP_URL", "http://localhost:5173").rstrip("/")
# Where the browser reaches the API: http://localhost:8000 locally, and
# <site>/api on the cloud (see api/site.py). No trailing slash.
PUBLIC_API_URL = os.environ.get("PUBLIC_API_URL", "http://localhost:8000").rstrip("/")


class VerifyResult(StrEnum):
    ok = "ok"
    expired = "expired"
    invalid = "invalid"


def make_token(user: User, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "iat": now,
        "exp": now + TOKEN_LIFETIME,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def verify_link(user: User) -> str:
    return f"{PUBLIC_API_URL}/auth/verify-email?token={make_token(user)}"


def send_verification_email(user_id: uuid.UUID, email: str, link: str) -> bool:
    """Send the confirmation email. Takes plain values, not the User, because
    it runs as a background task after the request's database session closed."""
    text = (
        "Hello,\n\n"
        "Please confirm your email address for the wheat field app by opening "
        "this link:\n\n"
        f"{link}\n\n"
        "The link works for 24 hours. If you did not create an account, you "
        "can ignore this email.\n"
    )
    return send_email(email, "Confirm your email address", text)


def confirm_email(token: str, db: Session) -> VerifyResult:
    """Set email_verified_at for the user in the token. Does commit.

    invalid: a forged or broken token, a deleted user, or an address that
    changed since the email was sent.
    """
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["sub", "email", "exp"]},
        )
        user_id = uuid.UUID(payload["sub"])
    except ExpiredSignatureError:
        return VerifyResult.expired
    except (InvalidTokenError, ValueError, TypeError, AttributeError):
        return VerifyResult.invalid

    user = db.get(User, user_id)
    if user is None or user.email != payload["email"]:
        return VerifyResult.invalid
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
        db.commit()
    return VerifyResult.ok
