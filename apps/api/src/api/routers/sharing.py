"""Owner routes for sharing a field (S6-32): the join code and the allowed emails.

A user joins with a code only if the user's email is on the allowed list. The
join route itself comes in S6-33.
"""

import datetime
import secrets

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from api.auth.permissions import ROLE_RANK
from api.db.models.field import Field
from api.db.models.field_allowed_email import FieldAllowedEmail
from api.db.models.field_join_code import FieldJoinCode
from api.db.models.field_member import FieldMember, FieldRole
from api.routers.auth import CurrentUser, DbSession
from api.schemas.user import EmailInput

router = APIRouter(prefix="/fields/{field_id}", tags=["sharing"])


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
