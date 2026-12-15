"""Routes for sharing a field.

The owner routes (S6-32) make the join code and keep the list of allowed
emails. A user joins with the code only if the user's own email is on that
list (S6-33). The member routes (S6-33) list the members and let a user leave
or an owner remove someone.
"""

import datetime
import secrets
import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel
from pydantic import Field as PydanticField
from sqlalchemy import Select, or_, select, update
from sqlalchemy.exc import IntegrityError

from api.auth.permissions import ROLE_RANK, require_role
from api.db.models.field import Field
from api.db.models.field_allowed_email import FieldAllowedEmail
from api.db.models.field_join_code import FieldJoinCode
from api.db.models.field_member import FieldMember, FieldRole
from api.db.models.user import User
from api.rate_limit import RateLimiter, check
from api.routers.auth import CurrentUser, DbSession, VerifiedUser, client_ip
from api.schemas.user import EmailInput

router = APIRouter(prefix="/fields/{field_id}", tags=["sharing"])
# POST /fields/join has no field ID in the path, so it has its own router
join_router = APIRouter(prefix="/fields", tags=["sharing"])

# A code can be guessed, so joining is limited like logging in. Only failed
# tries count, per user and per address. Every try is counted first and a try
# that works gives its count back, so tries at the same moment cannot pass the
# limit. Many people may join from one office address, so successful joins
# never block it.
JOIN_FAILURES_PER_USER = RateLimiter(limit=10, window_seconds=15 * 60)
JOIN_FAILURES_PER_IP = RateLimiter(limit=30, window_seconds=5 * 60)

# One answer for a wrong code and for an email that is not on the list, so a
# guesser cannot tell a real code from a wrong one
JOIN_REFUSED = "This code is not valid for your account."


class JoinCodeRead(BaseModel):
    code: str
    created_at: datetime.datetime
    expires_at: datetime.datetime | None


class AllowedEmailCreate(EmailInput):
    role: FieldRole


class AllowedEmailRead(BaseModel):
    email: str
    role: FieldRole
    used_at: datetime.datetime | None


class JoinRequest(BaseModel):
    code: str = PydanticField(min_length=1, max_length=64)


class JoinResult(BaseModel):
    field_id: int
    role: FieldRole


class MemberRead(BaseModel):
    user_id: uuid.UUID
    email: str
    role: FieldRole
    joined_at: datetime.datetime


def require_owner(field_id: int, user: CurrentUser, db: DbSession) -> None:
    """Stop the request unless the user owns the field.

    Non-members get 404, so nobody can find out which field IDs exist. A viewer
    can see the field, so a viewer gets 403.
    """
    role = db.scalar(
        select(FieldMember.role)
        .join(Field, Field.id == FieldMember.field_id)
        .where(Field.id == field_id, FieldMember.user_id == user.id)
    )
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")
    if ROLE_RANK[role] < ROLE_RANK[FieldRole.owner]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can do this")


def active_code() -> Select[tuple[FieldJoinCode]]:
    """The codes that are not revoked and not expired."""
    return select(FieldJoinCode).where(
        FieldJoinCode.revoked_at.is_(None),
        or_(
            FieldJoinCode.expires_at.is_(None),
            FieldJoinCode.expires_at > datetime.datetime.now(datetime.UTC),
        ),
    )


@router.post(
    "/join-code", response_model=JoinCodeRead, status_code=status.HTTP_201_CREATED
)
def create_join_code(field_id: int, user: CurrentUser, db: DbSession) -> FieldJoinCode:
    """Make a new join code. The old code of the field stops working."""
    require_owner(field_id, user, db)
    db.execute(
        update(FieldJoinCode)
        .where(FieldJoinCode.field_id == field_id, FieldJoinCode.revoked_at.is_(None))
        .values(revoked_at=datetime.datetime.now(datetime.UTC))
    )
    new_code = FieldJoinCode(field_id=field_id, code=secrets.token_urlsafe(12))
    db.add(new_code)
    db.commit()
    return new_code


@router.get("/join-code", response_model=JoinCodeRead | None)
def read_join_code(
    field_id: int, user: CurrentUser, db: DbSession
) -> FieldJoinCode | None:
    """The code that works now, or null when the field has none."""
    require_owner(field_id, user, db)
    return db.scalar(active_code().where(FieldJoinCode.field_id == field_id))


@router.get("/allowed-emails", response_model=list[AllowedEmailRead])
def list_allowed_emails(
    field_id: int, user: CurrentUser, db: DbSession
) -> list[FieldAllowedEmail]:
    require_owner(field_id, user, db)
    return list(
        db.scalars(
            select(FieldAllowedEmail)
            .where(FieldAllowedEmail.field_id == field_id)
            .order_by(FieldAllowedEmail.email)
        )
    )


@router.post(
    "/allowed-emails",
    response_model=AllowedEmailRead,
    status_code=status.HTTP_201_CREATED,
)
def add_allowed_email(
    field_id: int, data: AllowedEmailCreate, user: CurrentUser, db: DbSession
) -> FieldAllowedEmail:
    require_owner(field_id, user, db)
    row = FieldAllowedEmail(field_id=field_id, email=data.email, role=data.role)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This email is already on the list"
        ) from None
    return row


@router.delete("/allowed-emails", status_code=status.HTTP_204_NO_CONTENT)
def remove_allowed_email(
    field_id: int, data: EmailInput, user: CurrentUser, db: DbSession
) -> Response:
    require_owner(field_id, user, db)
    row = db.scalar(
        select(FieldAllowedEmail).where(
            FieldAllowedEmail.field_id == field_id,
            FieldAllowedEmail.email == data.email,
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Email not on the list")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@join_router.post("/join", response_model=JoinResult)
def join_field(
    data: JoinRequest, request: Request, user: VerifiedUser, db: DbSession
) -> JoinResult:
    """Join the field of the code, with the role that the owner gave the email.

    Only a confirmed user can join (S9-04), because the email is what the
    owner's list trusts. The try counts as a failure before the checks and a
    successful join removes it again, like logging in.

    Joining is idempotent. A member who enters a valid code of the field gets
    200 with the role they have, and their allowed email is not used up.
    """
    ip_key = client_ip(request)
    user_key = str(user.id)
    check(JOIN_FAILURES_PER_IP.acquire(ip_key))
    check(JOIN_FAILURES_PER_USER.acquire(user_key))

    def succeeded(field_id: int, role: FieldRole) -> JoinResult:
        JOIN_FAILURES_PER_USER.forget(user_key)
        JOIN_FAILURES_PER_IP.release(ip_key)
        return JoinResult(field_id=field_id, role=role)

    join_code = db.scalar(active_code().where(FieldJoinCode.code == data.code.strip()))
    if join_code is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, JOIN_REFUSED)
    field_id = join_code.field_id

    # The user knows the field already, so the answer gives nothing away
    member_role = db.scalar(
        select(FieldMember.role).where(
            FieldMember.field_id == field_id, FieldMember.user_id == user.id
        )
    )
    if member_role is not None:
        return succeeded(field_id, member_role)

    # Locked, so two requests with the same email cannot both use it
    allowed = db.scalar(
        select(FieldAllowedEmail)
        .where(
            FieldAllowedEmail.field_id == field_id,
            FieldAllowedEmail.email == user.email,
        )
        .with_for_update()
    )
    # A used email does not work again, also after its user left the field.
    # The owner removes the email and adds it again to let them back in.
    if allowed is None or allowed.used_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, JOIN_REFUSED)

    db.add(FieldMember(field_id=field_id, user_id=user.id, role=allowed.role))
    allowed.used_at = datetime.datetime.now(datetime.UTC)
    role = allowed.role
    try:
        db.commit()
    except IntegrityError:
        # Another request made the user a member at the same moment. That
        # request used the email, so this one answers with the stored role.
        db.rollback()
        stored_role = db.scalar(
            select(FieldMember.role).where(
                FieldMember.field_id == field_id, FieldMember.user_id == user.id
            )
        )
        if stored_role is None:
            raise
        return succeeded(field_id, stored_role)
    return succeeded(field_id, role)


@router.get("/members", response_model=list[MemberRead])
def list_members(field_id: int, user: CurrentUser, db: DbSession) -> list[MemberRead]:
    """Everyone on the field, owners first. Any member may see the list."""
    require_role(field_id, user, db, FieldRole.viewer)
    rows = db.execute(
        select(FieldMember, User.email)
        .join(User, User.id == FieldMember.user_id)
        .where(FieldMember.field_id == field_id)
        .order_by(FieldMember.role, User.email)
    )
    return [
        MemberRead(
            user_id=member.user_id,
            email=email,
            role=member.role,
            joined_at=member.created_at,
        )
        for member, email in rows
    ]


@router.delete("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    field_id: int, user_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> Response:
    """Leave the field (your own user ID), or, as an owner, remove someone.

    The last owner cannot leave or be removed, because nobody could manage the
    field then. The owner can delete the field instead.
    """
    _field, role = require_role(field_id, user, db, FieldRole.viewer)
    if user_id != user.id and ROLE_RANK[role] < ROLE_RANK[FieldRole.owner]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can do this")

    # Lock the owner rows, so two owners who remove each other at the same
    # moment run one after the other and the second sees one owner left
    owners = db.scalars(
        select(FieldMember.user_id)
        .where(FieldMember.field_id == field_id, FieldMember.role == FieldRole.owner)
        .with_for_update()
    ).all()
    # The caller may have been removed or made a viewer after require_role
    # read the role. Read it again under a lock, in this transaction, and give
    # the same answers as above if it changed.
    current_role = db.scalar(
        select(FieldMember.role)
        .where(FieldMember.field_id == field_id, FieldMember.user_id == user.id)
        .with_for_update()
    )
    if current_role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")
    if user_id != user.id and ROLE_RANK[current_role] < ROLE_RANK[FieldRole.owner]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can do this")
    member = db.get(FieldMember, (field_id, user_id))
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    if member.role == FieldRole.owner and len(owners) <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A field needs at least one owner. Invite another owner first, "
            "or delete the field.",
        )
    db.delete(member)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
