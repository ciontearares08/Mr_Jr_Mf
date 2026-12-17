from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.db.models.field_member import FieldMember, FieldRole
from api.db.models.user import User
from api.settings import demo_mode

# A higher role may do everything that a lower role may do.
ROLE_RANK = {FieldRole.viewer: 0, FieldRole.owner: 1}


def require_role(
    field_id: int, user: User, db: Session, role: FieldRole
) -> tuple[Field, FieldRole]:
    """Return the field and the user's role on it, if the role is high enough.

    Non-members get 404, not 403, so nobody can find out which field IDs exist.
    In demo mode the admin (a presenter) may view every field, but changes
    only the fields they own.
    """
    row = db.execute(
        select(Field, FieldMember.role)
        .join(FieldMember)
        .where(Field.id == field_id, FieldMember.user_id == user.id)
    ).one_or_none()
    if row is None and role == FieldRole.viewer and admin_sees_all(user):
        field = db.get(Field, field_id)
        if field is not None:
            return field, FieldRole.viewer
    if row is None or ROLE_RANK[row.role] < ROLE_RANK[role]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")
    return row.Field, row.role


def admin_sees_all(user: User) -> bool:
    """True when the user may view every field: an admin, in demo mode."""
    return user.is_presenter and demo_mode()
