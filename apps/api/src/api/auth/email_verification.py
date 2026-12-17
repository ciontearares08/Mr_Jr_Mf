"""Confirm that a user owns their email address (S9-04).

At registration the API sends a link to the address. The link holds a signed
token (a JWT) with the user's id and the address, and it expires after 24
hours. The link opens the web app's /email-verified page, and the user
confirms there with a button that posts the token to POST /auth/verify-email,
which sets users.email_verified_at. A button and not the link itself, because
mail scanners open links on their own and would confirm addresses nobody
checked. The token needs no table: it is checked by its signature, and
confirming twice changes nothing.

A user who changes their address (PATCH /auth/email) gets the same kind of
link at the new address, with the new address as new_email in the token. The
account keeps its old, confirmed address until the link is used, so a typo
cannot lock the user out or make the account look unconfirmed.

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
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.db.models.user import User
from api.mailer import EMAIL_ENABLED, send_email

TOKEN_LIFETIME = timedelta(hours=24)
# The same key as the access tokens, but another audience, so neither token
# works in place of the other
JWT_SECRET_KEY = os.environ["JWT_SECRET_KEY"]
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "agriculture-api"
JWT_AUDIENCE = "agriculture-verify-email"

# The web app, where the link in the email goes: http://localhost:5173
# locally, the site's address on the cloud. No trailing slash. Required when
# emails are sent, so a missing value on the cloud cannot send localhost links.
if EMAIL_ENABLED:
    APP_URL = os.environ["APP_URL"].rstrip("/")
else:
    APP_URL = os.environ.get("APP_URL", "http://localhost:5173").rstrip("/")


class VerifyResult(StrEnum):
    ok = "ok"
    expired = "expired"
    invalid = "invalid"


def make_token(
    user: User, now: datetime | None = None, new_email: str | None = None
) -> str:
    now = now or datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "iat": now,
        "exp": now + TOKEN_LIFETIME,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    if new_email is not None:
        payload["new_email"] = new_email
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def verify_link(user: User, new_email: str | None = None) -> str:
    # Fragment (#token=), not query (?token=): browsers never send fragments to
    # the server, so the token (which holds the user's email and ID) is never
    # written into Cloud Run or proxy access logs.
    return f"{APP_URL}/email-verified#token={make_token(user, new_email=new_email)}"


def send_verification_email(user: User) -> bool:
    """Send the confirmation email, inside the request. Not as a background
    task: on Cloud Run the CPU is throttled once the response is sent, so the
    email could stall or be lost. Never raises, see send_email."""
    link = verify_link(user)
    text = (
        "Hello,\n\n"
        "Please confirm your email address for the wheat field app: open this "
        "link and choose Confirm.\n\n"
        f"{link}\n\n"
        "The link works for 24 hours. If you did not create an account, you "
        "can ignore this email.\n"
    )
    return send_email(user.email, "Confirm your email address", text)


def send_email_change_email(user: User, new_email: str) -> bool:
    """Send the link that moves the account to new_email, to new_email.
    Never raises, see send_email."""
    link = verify_link(user, new_email=new_email)
    text = (
        "Hello,\n\n"
        "Someone asked to use this email address for an account in the wheat "
        "field app. To confirm the change, open this link and choose Confirm.\n\n"
        f"{link}\n\n"
        "The link works for 24 hours. Until then the account keeps its old "
        "address. If you did not ask for this, you can ignore this email.\n"
    )
    return send_email(new_email, "Confirm your new email address", text)


def confirm_email(token: str, db: Session) -> VerifyResult:
    """Set email_verified_at for the user in the token. Does commit.

    invalid: a forged or broken token, a deleted user, a token for another
    address than the user's, or a new address that a confirmed account took
    in the meantime.

    A token with new_email moves the account to that address and confirms it.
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
    if user is None:
        return VerifyResult.invalid
    new_email = payload.get("new_email")
    if isinstance(new_email, str):
        return confirm_email_change(user, payload["email"], new_email, db)
    if user.email != payload["email"]:
        return VerifyResult.invalid
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
        db.commit()
    return VerifyResult.ok


def confirm_email_change(
    user: User, old_email: str, new_email: str, db: Session
) -> VerifyResult:
    """Move the account to new_email, which the user just proved they own."""
    if user.email == new_email and user.email_verified_at is not None:
        # The link was used already
        return VerifyResult.ok
    if user.email != old_email:
        # The address changed after this link was sent
        return VerifyResult.invalid
    holder = db.scalar(
        select(User)
        .where(User.email == new_email, User.id != user.id)
        .with_for_update()
    )
    if holder is not None:
        if holder.email_verified_at is not None:
            return VerifyResult.invalid
        # Someone registered the address and never confirmed it. The user who
        # confirms now owns the address, as in take_over_account. An
        # unconfirmed account cannot create or join fields, so it holds no data.
        db.delete(holder)
        db.flush()
    user.email = new_email
    user.email_verified_at = datetime.now(UTC)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return VerifyResult.invalid
    return VerifyResult.ok
