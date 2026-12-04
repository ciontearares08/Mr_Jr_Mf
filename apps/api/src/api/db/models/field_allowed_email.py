import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from api.db.base import Base
from api.db.models.field_member import FieldRole


class FieldAllowedEmail(Base):
    __tablename__ = "field_allowed_emails"
    __table_args__ = (
        UniqueConstraint(
            "field_id", "email", name="uq_field_allowed_emails_field_email"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    field_id: Mapped[int] = mapped_column(
        ForeignKey("fields.id", ondelete="CASCADE"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[FieldRole] = mapped_column(
        Enum(FieldRole, name="field_role", create_type=False), nullable=False
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
