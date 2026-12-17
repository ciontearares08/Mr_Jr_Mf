"""Sign-in with short access tokens and a refresh token in an HttpOnly cookie.

Every signed-in device has one AuthSession row. The device holds two tokens:

- An access token (a JWT, 15 minutes) that the frontend sends as
  "Authorization: Bearer ...". Every request checks that its session still
  exists, so deleting the session signs the device out at once.
- A refresh token in an HttpOnly cookie that JavaScript can't read. The frontend
  calls POST /auth/refresh with it to get a new access token. Each refresh
  replaces the refresh token. If an old one comes back later, someone may have
  copied it, so the session is ended.
"""

import hashlib
import logging
import os
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from email_validator import EmailNotValidError
from fastapi import (
    APIRouter,
    Cookie,
    Depends,
    HTTPException,
    Request,
    Response,
    status,
)
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from geoalchemy2.shape import to_shape
from jwt.exceptions import InvalidTokenError
from psycopg.errors import UniqueViolation
from pwdlib import PasswordHash
from shapely.geometry import mapping
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from api import google_login
from api.auth import email_verification
from api.db.models.auth_session import AuthSession
from api.db.models.field import Field
from api.db.models.field_allowed_email import FieldAllowedEmail
from api.db.models.field_event import FieldEvent
from api.db.models.field_member import FieldMember, FieldRole
from api.db.models.oauth_account import OAuthAccount
from api.db.models.user import User
from api.db.session import get_db
from api.rate_limit import RateLimiter, check
from api.schemas.common import GeoJSONPolygon
from api.schemas.user import (
    AccountDeleteRequest,
    AccountDeletionPreview,
    AuthProviders,
    EmailChange,
    ExportedAllowedEmail,
    ExportedField,
    ExportedFieldEvent,
    ExportedOAuthAccount,
    ExportedSession,
    PasswordChange,
    SoleOwnedField,
    Token,
    UserCreate,
    UserDataExport,
    UserRead,
    VerifyEmailRequest,
    VerifyEmailResult,
    normalize_email,
)

# ROUTER SETUP
router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)

# AUTH DEFAULTS
JWT_SECRET_KEY = os.environ["JWT_SECRET_KEY"]
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "agriculture-api"
JWT_AUDIENCE = "agriculture-web"
ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
SESSION_LIFETIME = timedelta(days=30)

# Rate limits for the public login and sign-up (S4-36 follow-up 10). Failed
# logins count per email, so one account cannot be guessed at speed from many
# addresses. Every login and sign-up counts per IP address, so one address
# cannot try many accounts or create accounts in bulk.
LOGIN_FAILURES_PER_EMAIL = RateLimiter(limit=10, window_seconds=15 * 60)
LOGIN_ATTEMPTS_PER_IP = RateLimiter(limit=30, window_seconds=5 * 60)
SIGNUPS_PER_IP = RateLimiter(limit=10, window_seconds=60 * 60)
# Its own count, so many Google clicks from one office address cannot block
# the password logins from there
GOOGLE_LOGINS_PER_IP = RateLimiter(limit=30, window_seconds=5 * 60)
# Each confirmation email counts against the daily limit of the email service
# (300 on the free Brevo plan), so a user can only ask for a few more (S9-04)
VERIFY_EMAILS_PER_USER = RateLimiter(limit=3, window_seconds=60 * 60)

REFRESH_COOKIE_NAME = "refresh_token"
# The browser only sends the cookie to /auth/*, not with every API request.
# On the cloud the API is under /api (see api/site.py), so the deploy sets
# REFRESH_COOKIE_PATH=/api/auth.
REFRESH_COOKIE_PATH = os.environ.get("REFRESH_COOKIE_PATH", "/auth")
# Browsers drop Secure cookies on plain http, except on localhost in most of them.
# Set REFRESH_COOKIE_SECURE=false for local http setups where the cookie gets lost.
REFRESH_COOKIE_SECURE = os.environ.get(
    "REFRESH_COOKIE_SECURE", "true"
).strip().lower() not in {"false", "0", "no", "off"}
# Two tabs may refresh with the same cookie at once, and a refresh response can
# get lost. Then the browser sends the token that was just replaced. That is not
# theft, so allow it for a short time.
REFRESH_REUSE_GRACE = timedelta(seconds=30)

password_hasher = PasswordHash.recommended()
DUMMY_HASH = password_hasher.hash("dummy-password-needed-for-timing")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token")
# For sign-out, which also works with only the refresh cookie
optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/token", auto_error=False)

DbSession = Annotated[Session, Depends(get_db)]


# AUTH FUNCTIONS
def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    """False for a user without a password (Google only), after the same work."""
    if stored_hash is None:
        # Hash anyway, so the response time does not show the user has no password
        password_hasher.verify(password, DUMMY_HASH)
        return False
    return password_hasher.verify(password, stored_hash)


def unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def authenticate_user(email: str, password: str, db: Session) -> User | None:
    try:
        email = normalize_email(email)
    except EmailNotValidError:
        return None

    user = db.scalar(select(User).where(User.email == email))

    if user is None:
        # Hash anyway so response time doesn't reveal which emails exist
        verify_password(password, DUMMY_HASH)
        return None

    if not verify_password(password, user.password_hash):
        return None

    return user


def hash_refresh_secret(secret: str) -> str:
    # The secret is 32 random bytes, so a fast hash is enough (unlike passwords).
    return hashlib.sha256(secret.encode()).hexdigest()


def new_refresh_secret(auth_session: AuthSession) -> str:
    """Give the session a new refresh token and return the cookie value for it."""
    secret = secrets.token_urlsafe(32)
    auth_session.refresh_token_hash = hash_refresh_secret(secret)
    # The session ID lets /refresh find the session even for an old, replaced token.
    return f"{auth_session.id}.{secret}"


def delete_expired_sessions(db: Session, now: datetime) -> None:
    """Delete the expired sessions of every user, not only the current one.

    An expired session can never be refreshed again, so its row only waits to
    be cleaned up. Sign-in and refresh both do it, so the rows do not pile up
    while users stay signed in for weeks without signing in again.
    """
    db.execute(delete(AuthSession).where(AuthSession.expires_at < now))


def start_session(user_id: UUID, db: Session) -> tuple[AuthSession, str]:
    """Create a session and return it with its refresh cookie value."""
    now = datetime.now(UTC)

    delete_expired_sessions(db, now)
    auth_session = AuthSession(
        id=uuid4(),
        user_id=user_id,
        expires_at=now + SESSION_LIFETIME,
    )
    cookie_value = new_refresh_secret(auth_session)
    db.add(auth_session)
    db.commit()

    return auth_session, cookie_value


def create_access_token(auth_session: AuthSession) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(auth_session.user_id),
        "sid": str(auth_session.id),
        "iat": now,
        "exp": now + ACCESS_TOKEN_LIFETIME,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }

    return jwt.encode(
        payload,
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM,
    )


def set_refresh_cookie(response: Response, value: str, expires_at: datetime) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=value,
        # Starlette needs exactly UTC, not the offset Postgres hands back
        expires=expires_at.astimezone(UTC),
        path=REFRESH_COOKIE_PATH,
        secure=REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        secure=REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite="lax",
    )


def token_response(auth_session: AuthSession, response: Response) -> Token:
    response.headers["Cache-Control"] = "no-store"
    return Token(
        access_token=create_access_token(auth_session),
        expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
    )


def refresh_failed() -> HTTPException:
    """A 401 that also deletes the refresh cookie in the browser."""
    cleared = Response()
    clear_refresh_cookie(cleared)
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Session expired, please sign in again",
        headers={
            "set-cookie": cleared.headers["set-cookie"],
            "Cache-Control": "no-store",
        },
    )


def parse_refresh_cookie(value: str | None) -> tuple[UUID, str] | None:
    if not value:
        return None
    session_id, _, secret = value.partition(".")
    try:
        return UUID(session_id), secret
    except ValueError:
        return None


def session_for_refresh_cookie(value: str | None, db: Session) -> AuthSession | None:
    """The live session that the cookie belongs to, or None.

    The cookie must hold the current or the previous refresh token of the session,
    so the session ID alone is not enough.
    """
    parsed = parse_refresh_cookie(value)
    if parsed is None:
        return None
    session_id, secret = parsed

    auth_session = db.get(AuthSession, session_id)
    if auth_session is None or auth_session.expires_at <= datetime.now(UTC):
        return None

    presented_hash = hash_refresh_secret(secret)
    known_hashes = [
        auth_session.refresh_token_hash,
        auth_session.previous_refresh_token_hash,
    ]
    if any(
        known is not None and secrets.compare_digest(presented_hash, known)
        for known in known_hashes
    ):
        return auth_session
    return None


def get_current_session(
    token: Annotated[str, Depends(oauth2_scheme)], db: DbSession
) -> AuthSession:
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={"require": ["sub", "sid", "exp"]},
        )
        session_id = UUID(payload["sid"])
    except (InvalidTokenError, ValueError, TypeError, AttributeError) as e:
        raise unauthorized("Invalid or expired token") from e

    auth_session = db.get(AuthSession, session_id)

    # No row means the device signed out, or was signed out by another device
    if auth_session is None or auth_session.expires_at <= datetime.now(UTC):
        raise unauthorized("Invalid or expired token")

    return auth_session


def get_current_user(
    auth_session: Annotated[AuthSession, Depends(get_current_session)],
) -> User:
    return auth_session.user


def check_current_password(user: User, password: str) -> None:
    if user.password_hash is None:
        # A Google-only user has no current password to confirm the change with
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This account signs in with Google and has no password",
        )
    if not verify_password(password, user.password_hash):
        # 400, not 401: a 401 would make the frontend think it was signed out
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )


def commit_unique_email(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        email_taken = (
            isinstance(e.orig, UniqueViolation)
            and e.orig.diag.constraint_name == "users_email_key"
        )
        if email_taken:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered",
            ) from e
        raise


def get_signing_out_session(
    token: Annotated[str | None, Depends(optional_oauth2_scheme)],
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> AuthSession:
    """The session from the access token, or else from the refresh cookie.

    A device whose access token expired can still sign out with its cookie.
    """
    if token is not None:
        try:
            return get_current_session(token, db)
        except HTTPException:
            pass

    auth_session = session_for_refresh_cookie(refresh_token, db)
    if auth_session is None:
        raise unauthorized("Invalid or expired token")
    return auth_session


def get_verified_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    """The current user, if they confirmed their email address (S9-04).

    For routes that trust the address, like joining a field with a code
    (S6-33), which checks it against the owner's list.
    """
    if user.email_verified_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please confirm your email address first",
        )
    return user


CurrentSession = Annotated[AuthSession, Depends(get_current_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
VerifiedUser = Annotated[User, Depends(get_verified_user)]
SigningOutSession = Annotated[AuthSession, Depends(get_signing_out_session)]


def client_ip(request: Request) -> str:
    """The caller's address, as the proxy in front of the API saw it.

    Cloud Run adds the caller's address at the end of X-Forwarded-For, after
    any value the caller sent. The last entry is the only one a caller cannot
    choose. Uvicorn (--forwarded-allow-ips='*' in the Dockerfile) puts the
    first entry in request.client, so that one is not used here. Without the
    header (make api-dev, the tests), the address of the connection is used.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.rsplit(",", 1)[-1].strip()
    if last:
        return last
    return request.client.host if request.client else "unknown"


def email_key(raw_email: str) -> str:
    """The email as the database stores it, so Bob@x.dk and bob@x.dk count
    as one account. A string that is no email still gets a key."""
    try:
        return normalize_email(raw_email)
    except EmailNotValidError:
        return raw_email.strip().casefold()


# ROUTES
@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
)
def register_user(data: UserCreate, request: Request, db: DbSession) -> UserRead:
    check(SIGNUPS_PER_IP.acquire(client_ip(request)))

    user = abandoned_account(data.email, db)
    if user is not None:
        take_over_account(user, data.password, db)
    else:
        user = User(
            email=data.email,
            password_hash=hash_password(data.password),
        )
        db.add(user)
    commit_unique_email(db)
    db.refresh(user)
    # Inside the request, see send_verification_email. A failed email does not
    # fail the registration: the user can ask for it again.
    email_verification.send_verification_email(user)

    return UserRead.model_validate(user)


def abandoned_account(email: str, db: Session) -> User | None:
    """The account with this email, if nobody confirmed it within the life of
    the confirmation link (24 hours).

    Whoever registered it could not open the link, so the address may not be
    theirs. Without this, anyone could register someone else's address and
    block that person from ever signing up with a password. The row is locked,
    so two registrations at the same moment cannot both take it over.
    """
    cutoff = datetime.now(UTC) - email_verification.TOKEN_LIFETIME
    return db.scalar(
        select(User)
        .where(
            User.email == email,
            User.email_verified_at.is_(None),
            User.created_at < cutoff,
        )
        .with_for_update()
    )


def take_over_account(user: User, password: str, db: Session) -> None:
    """Give an abandoned account to the person who registers its address now.

    An unconfirmed account cannot create a field (VerifiedUser on the route),
    so it has no fields to hand over. Whoever registered it before loses every
    way in:
    the password, the sessions and any Google link. Does not commit.
    """
    user.password_hash = hash_password(password)
    user.created_at = datetime.now(UTC)
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    db.execute(delete(OAuthAccount).where(OAuthAccount.user_id == user.id))


@router.post("/verify-email", response_model=VerifyEmailResult)
def verify_email(data: VerifyEmailRequest, db: DbSession) -> VerifyEmailResult:
    """Confirm the address with the token from the link in the email.

    The link opens the web app's /email-verified page, and its Confirm button
    calls this. Not a GET on the link itself, because mail scanners open links
    on their own and would confirm an address that nobody checked. Needs no
    sign-in, because the token proves that the user got the email.
    """
    result = email_verification.confirm_email(data.token, db)
    return VerifyEmailResult(result=result.value)


@router.post("/verify-email/resend", status_code=status.HTTP_204_NO_CONTENT)
def resend_verification_email(user: CurrentUser) -> None:
    if user.email_verified_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your email address is already confirmed",
        )
    check(VERIFY_EMAILS_PER_USER.acquire(str(user.id)))
    email_verification.send_verification_email(user)


@router.post("/token", response_model=Token)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    request: Request,
    response: Response,
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> Token:
    # Checked before the password, so a blocked caller learns nothing about it.
    # The attempt counts as a failure before the password is checked, and a
    # correct password removes it again. Requests sent at the same moment
    # therefore cannot all pass while the slow password check runs.
    check(LOGIN_ATTEMPTS_PER_IP.acquire(client_ip(request)))
    email = email_key(form.username)
    check(LOGIN_FAILURES_PER_EMAIL.acquire(email))

    user = authenticate_user(form.username, form.password, db)

    if user is None:
        raise unauthorized("Incorrect email or password")
    LOGIN_FAILURES_PER_EMAIL.forget(email)

    # The new cookie replaces the old one, so end the session of the old cookie
    old_session = session_for_refresh_cookie(refresh_token, db)
    if old_session is not None:
        db.delete(old_session)

    auth_session, cookie_value = start_session(user.id, db)
    set_refresh_cookie(response, cookie_value, auth_session.expires_at)

    return token_response(auth_session, response)


@router.post("/refresh", response_model=Token)
def refresh(
    response: Response,
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> Token:
    parsed = parse_refresh_cookie(refresh_token)
    if parsed is None:
        raise refresh_failed()
    session_id, secret = parsed

    # Lock the row so two refreshes of the same session run one after the other
    auth_session = db.scalar(
        select(AuthSession).where(AuthSession.id == session_id).with_for_update()
    )
    now = datetime.now(UTC)
    if auth_session is None or auth_session.expires_at <= now:
        raise refresh_failed()
    # This session is valid and locked, so cleaning up the others cannot touch it
    delete_expired_sessions(db, now)

    presented_hash = hash_refresh_secret(secret)
    is_current = secrets.compare_digest(presented_hash, auth_session.refresh_token_hash)
    is_previous = auth_session.previous_refresh_token_hash is not None and (
        secrets.compare_digest(presented_hash, auth_session.previous_refresh_token_hash)
    )
    just_replaced = (
        is_previous
        and auth_session.refreshed_at is not None
        and now - auth_session.refreshed_at < REFRESH_REUSE_GRACE
    )

    if is_current or just_replaced:
        # For a just-replaced token, another tab refreshed a moment ago or the
        # response with the new cookie got lost. Give this request a new cookie
        # too. The replaced token becomes the previous one, so it counts as reuse
        # if it comes back after the grace period.
        auth_session.previous_refresh_token_hash = auth_session.refresh_token_hash
        if is_current:
            # Only a real rotation restarts the grace period, so it cannot grow
            auth_session.refreshed_at = now
        cookie_value = new_refresh_secret(auth_session)
        db.commit()
        set_refresh_cookie(response, cookie_value, auth_session.expires_at)
        return token_response(auth_session, response)

    if is_previous:
        # An old refresh token came back. It may have been stolen, so end the
        # session for everyone who holds it.
        db.delete(auth_session)
        db.commit()
        raise refresh_failed()

    # A wrong secret. Do not end the session: then anyone who knows a session ID
    # (it is in every access token) could sign that user out.
    db.rollback()
    raise refresh_failed()


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(auth_session: SigningOutSession, response: Response, db: DbSession) -> None:
    db.delete(auth_session)
    db.commit()
    clear_refresh_cookie(response)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(
    auth_session: SigningOutSession, response: Response, db: DbSession
) -> None:
    db.execute(delete(AuthSession).where(AuthSession.user_id == auth_session.user_id))
    db.commit()
    clear_refresh_cookie(response)


@router.get("/me", response_model=UserRead)
def read_current_user(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)


def sole_owned_fields_for(
    user_id: UUID, db: Session, *, lock: bool = False
) -> list[Field]:
    """Fields where user_id is the only owner.

    When lock=True, locks the FieldMember owner rows for those fields first so
    a concurrent co-owner removal cannot leave an orphaned field.
    """
    owned_ids = list(
        db.scalars(
            select(FieldMember.field_id).where(
                FieldMember.user_id == user_id,
                FieldMember.role == FieldRole.owner,
            )
        )
    )
    if not owned_ids:
        return []
    owner_query = select(FieldMember.field_id, FieldMember.user_id).where(
        FieldMember.field_id.in_(owned_ids),
        FieldMember.role == FieldRole.owner,
    )
    if lock:
        owner_query = owner_query.with_for_update()
    owners_by_field: dict[int, set[UUID]] = {}
    for field_id, owner_id in db.execute(owner_query):
        owners_by_field.setdefault(field_id, set()).add(owner_id)
    sole_ids = [
        field_id for field_id, owners in owners_by_field.items() if owners == {user_id}
    ]
    if not sole_ids:
        return []
    return list(
        db.scalars(
            select(Field).where(Field.id.in_(sole_ids)).order_by(Field.id.desc())
        )
    )


@router.get("/me/export", response_model=UserDataExport)
def export_current_user_data(
    user: CurrentUser, response: Response, db: DbSession
) -> UserDataExport:
    """Download a portable JSON copy of the user's personal data (GDPR Art. 15 & 20)."""
    now = datetime.now(UTC)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Disposition"] = (
        'attachment; filename="sams-account-data.json"'
    )

    oauth_rows = db.scalars(
        select(OAuthAccount)
        .where(OAuthAccount.user_id == user.id)
        .order_by(OAuthAccount.created_at)
    ).all()
    session_rows = db.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.expires_at > now)
        .order_by(AuthSession.created_at)
    ).all()
    field_rows = db.execute(
        select(Field, FieldMember)
        .join(FieldMember, FieldMember.field_id == Field.id)
        .where(FieldMember.user_id == user.id)
        .order_by(Field.id.desc())
    ).all()

    owned_ids = [
        field.id for field, member in field_rows if member.role == FieldRole.owner
    ]
    allowed_by_field: dict[int, list[ExportedAllowedEmail]] = {}
    if owned_ids:
        for row in db.scalars(
            select(FieldAllowedEmail)
            .where(FieldAllowedEmail.field_id.in_(owned_ids))
            .order_by(FieldAllowedEmail.field_id, FieldAllowedEmail.email)
        ):
            allowed_by_field.setdefault(row.field_id, []).append(
                ExportedAllowedEmail(
                    email=row.email,
                    role=row.role.value,
                    created_at=row.created_at,
                    used_at=row.used_at,
                )
            )

    exported_fields = [
        ExportedField(
            id=field.id,
            name=field.name,
            role=member.role.value,
            joined_at=member.created_at,
            area_ha=field.area_ha,
            geometry=GeoJSONPolygon.model_validate(mapping(to_shape(field.geom))),
            sowing_date=field.sowing_date,
            sowing_window_start=field.sowing_window_start,
            sowing_window_end=field.sowing_window_end,
            created_at=field.created_at,
            allowed_emails=(
                allowed_by_field.get(field.id, [])
                if member.role == FieldRole.owner
                else None
            ),
        )
        for field, member in field_rows
    ]

    event_rows = db.scalars(
        select(FieldEvent)
        .where(FieldEvent.created_by == user.id)
        .order_by(FieldEvent.date.asc(), FieldEvent.id.asc())
    ).all()

    return UserDataExport(
        exported_at=now,
        user=UserRead.model_validate(user),
        oauth_accounts=[
            ExportedOAuthAccount(provider=row.provider, created_at=row.created_at)
            for row in oauth_rows
        ],
        sessions=[
            ExportedSession(
                id=row.id,
                created_at=row.created_at,
                refreshed_at=row.refreshed_at,
                expires_at=row.expires_at,
            )
            for row in session_rows
        ],
        fields=exported_fields,
        events=[
            ExportedFieldEvent(
                id=row.id,
                field_id=row.field_id,
                type=row.type,
                date=row.date,
                amount=float(row.amount),
                unit=row.unit,
                created_at=row.created_at,
            )
            for row in event_rows
        ],
    )


@router.get("/me/deletion-preview", response_model=AccountDeletionPreview)
def preview_account_deletion(
    user: CurrentUser, db: DbSession
) -> AccountDeletionPreview:
    """List fields that will be permanently deleted if the user deletes their account."""
    sole_owned = sole_owned_fields_for(user.id, db)
    return AccountDeletionPreview(
        sole_owned_fields=[
            SoleOwnedField(id=field.id, name=field.name) for field in sole_owned
        ]
    )


# How new the session of a Google-only user must be to delete the account
RECENT_LOGIN_FOR_DELETE = timedelta(minutes=10)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_current_user(
    data: AccountDeleteRequest,
    auth_session: CurrentSession,
    response: Response,
    db: DbSession,
) -> None:
    """Permanently delete the current user's account and sole-owned fields
    (GDPR Art. 17 right to erasure)."""
    user = auth_session.user
    if user.password_hash is not None:
        if not data.current_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Enter your current password to delete your account",
            )
        check_current_password(user, data.current_password)
    elif auth_session.created_at < datetime.now(UTC) - RECENT_LOGIN_FOR_DELETE:
        # No password to ask for: the user proves it is them with a fresh
        # Google login, so an open session on a shared computer is not enough.
        # 403, not 401: a 401 would make the frontend think it was signed out.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Log in with Google again to delete your account",
        )

    # Delete fields where this user is the sole owner so no orphaned fields remain
    for field in sole_owned_fields_for(user.id, db, lock=True):
        db.delete(field)

    # Remove the user's email from any remaining field invite lists
    db.execute(delete(FieldAllowedEmail).where(FieldAllowedEmail.email == user.email))

    # Deleting the user cascades auth_sessions, oauth_accounts, and remaining
    # field_members rows on shared fields.
    db.delete(user)
    db.commit()
    clear_refresh_cookie(response)


@router.patch("/email", status_code=status.HTTP_202_ACCEPTED)
def change_email(
    data: EmailChange, auth_session: CurrentSession, db: DbSession
) -> None:
    """Send a link to the new address. The account moves to it when the user
    opens the link and confirms (POST /auth/verify-email), and keeps its old
    address until then (GDPR Art. 16 right to rectification)."""
    user = auth_session.user
    check_current_password(user, data.current_password)

    if data.email == user.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New email must be different from the current email",
        )

    # A confirmed account, or one that was registered less than 24 hours ago,
    # holds the address. An older unconfirmed one is taken over on confirm.
    holder = db.scalar(select(User).where(User.email == data.email))
    cutoff = datetime.now(UTC) - email_verification.TOKEN_LIFETIME
    if holder is not None and (
        holder.email_verified_at is not None or holder.created_at >= cutoff
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    check(VERIFY_EMAILS_PER_USER.acquire(str(user.id)))
    email_verification.send_email_change_email(user, data.email)


@router.patch("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    data: PasswordChange, auth_session: CurrentSession, db: DbSession
) -> None:
    user = auth_session.user
    check_current_password(user, data.current_password)

    if data.new_password == data.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current password",
        )

    user.password_hash = hash_password(data.new_password)

    # Sign out every other device, but keep the one that changed the password
    db.execute(
        delete(AuthSession).where(
            AuthSession.user_id == user.id,
            AuthSession.id != auth_session.id,
        )
    )
    db.commit()


# SIGN IN WITH GOOGLE (see api/google_login.py)


def require_google() -> None:
    if not google_login.GOOGLE_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)


def google_failed() -> RedirectResponse:
    """Back to the login page, which shows that Google sign-in did not work."""
    return RedirectResponse(
        f"{google_login.APP_URL}/login?error=google",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/providers", response_model=AuthProviders)
def auth_providers() -> AuthProviders:
    """Which other ways to sign in are on, so the web app only shows those."""
    return AuthProviders(google=google_login.GOOGLE_ENABLED)


@router.get("/google/login", include_in_schema=False)
async def google_login_start(request: Request) -> RedirectResponse:
    """Send the browser to Google's sign-in page."""
    require_google()
    # Started on another address of the site: continue on the address Google
    # sends back to, or the callback would not get the sign-in cookie set
    # below. ?moved stops a loop if a proxy ever changed the address.
    if (
        not google_login.on_callback_address(request.url.netloc)
        and "moved" not in request.query_params
    ):
        return RedirectResponse(
            f"{google_login.login_uri()}?moved=1",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    # A redirect, not a 429, because the user clicked a link and would
    # otherwise see raw JSON
    if GOOGLE_LOGINS_PER_IP.acquire(client_ip(request)) is not None:
        return google_failed()
    try:
        return await google_login.oauth.google.authorize_redirect(
            request,
            google_login.GOOGLE_REDIRECT_URI,
            # Always show Google's account chooser, so a shared computer does
            # not silently sign in as the last Google account used here
            prompt="select_account",
        )
    except Exception:
        # Google's discovery document could not be loaded (Google or the
        # network is down): the login page, not a raw 500
        logger.warning("Could not start the Google sign-in", exc_info=True)
        return google_failed()


@router.get("/google/callback", include_in_schema=False)
async def google_login_callback(
    request: Request,
    db: DbSession,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> RedirectResponse:
    """Google sends the browser back here after the user signed in or cancelled.

    Authlib checks the state value, swaps the code for tokens and checks the
    ID token (signature, issuer, audience, expiry, nonce). Then the user is
    signed in exactly as after a password login: a new session, and the
    refresh cookie. The web app picks the session up from the cookie, so no
    token ever goes in a URL.
    """
    require_google()
    try:
        token = await google_login.oauth.google.authorize_access_token(request)
        claims = token.get("userinfo") or {}
        user = await run_in_threadpool(google_login.user_for_google, claims, db)
    except Exception:
        # Cancelled at Google, an old or forged callback, a token that fails a
        # check, or Google unreachable: in every case nobody is signed in.
        # The reason only goes to the log, never to the browser.
        logger.warning("Google sign-in failed", exc_info=True)
        return google_failed()
    # The database work runs in a thread, like in the other (sync) routes
    return await run_in_threadpool(sign_in_after_google, user, refresh_token, db)


def sign_in_after_google(
    user: User, refresh_token: str | None, db: Session
) -> RedirectResponse:
    """Start a session as /auth/token does, and send the browser to the app."""
    # The new cookie replaces the old one, so end the session of the old cookie
    old_session = session_for_refresh_cookie(refresh_token, db)
    if old_session is not None:
        db.delete(old_session)
    auth_session, cookie_value = start_session(user.id, db)

    # A page of the web app that picks the session up from the cookie and then
    # goes where a password login goes (the newest field, or /start)
    response = RedirectResponse(
        f"{google_login.APP_URL}/login/google",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    response.headers["Cache-Control"] = "no-store"
    set_refresh_cookie(response, cookie_value, auth_session.expires_at)
    return response
