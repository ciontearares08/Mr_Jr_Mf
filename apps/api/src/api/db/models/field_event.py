import datetime as dt
import uuid
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from api.db.base import Base


class EventType(StrEnum):
    irrigation = "irrigation"
    fertiliser = "fertiliser"


EVENT_UNITS: dict[EventType, str] = {
    EventType.irrigation: "mm",
    EventType.fertiliser: "kg N/ha",
}


class FieldEvent(Base):
    """One recorded agricultural action on a field (FR-16, UC-09).

    Stored with the user who logged it (`created_by`, SET NULL if that user
    deletes their account so co-owned fields keep their farm history).
    """

    __tablename__ = "field_events"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_field_events_amount_positive"),
        CheckConstraint(
            "type IN ('irrigation', 'fertiliser')",
            name="ck_field_events_type_valid",
        ),
        Index("ix_field_events_field_id_date", "field_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    field_id: Mapped[int] = mapped_column(
        ForeignKey("fields.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    date: Mapped[dt.date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
