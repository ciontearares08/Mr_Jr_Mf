"""Agricultural action recording for a field (FR-16, FR-17, UC-09).

Field owners can log irrigation (mm) and fertiliser (kg N/ha) applications up
to the current demo date, or remove them. Every change locks the field row and
queues a new APSIM simulation job so predictions reflect the updated history.
"""

from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from api.auth.permissions import require_role
from api.db.models.field import Field
from api.db.models.field_event import EVENT_UNITS, EventType, FieldEvent
from api.db.models.field_member import FieldRole
from api.db.models.user import User
from api.jobs.field_jobs import queue_field_job
from api.routers.auth import CurrentUser, DbSession
from api.schemas.event import (
    MAX_EVENTS_PER_FIELD,
    FieldEventCreate,
    FieldEventCreated,
    FieldEventDeleted,
    FieldEventRead,
)
from api.settings import get_demo_date
from api.weather.ensemble import OBSERVED_SEASON, season_dates

router = APIRouter(prefix="/fields", tags=["events"])


def _to_read(event: FieldEvent, email: str | None) -> FieldEventRead:
    return FieldEventRead(
        id=event.id,
        field_id=event.field_id,
        type=EventType(event.type),
        date=event.date,
        amount=float(event.amount),
        unit=event.unit,
        created_by_email=email,
        created_at=event.created_at,
    )


@router.get("/{field_id}/events", response_model=list[FieldEventRead])
def list_field_events(
    field_id: int, user: CurrentUser, db: DbSession
) -> list[FieldEventRead]:
    """List recorded agricultural actions for a field, oldest first."""
    require_role(field_id, user, db, FieldRole.viewer)
    rows = db.execute(
        select(FieldEvent, User.email)
        .outerjoin(User, FieldEvent.created_by == User.id)
        .where(FieldEvent.field_id == field_id)
        .order_by(FieldEvent.date.asc(), FieldEvent.id.asc())
    ).all()
    return [_to_read(event, email) for event, email in rows]


@router.post(
    "/{field_id}/events",
    response_model=FieldEventCreated,
    status_code=status.HTTP_201_CREATED,
)
def create_field_event(
    field_id: int,
    data: FieldEventCreate,
    user: CurrentUser,
    db: DbSession,
) -> FieldEventCreated:
    """Record an irrigation or fertiliser action and queue a new simulation."""
    require_role(field_id, user, db, FieldRole.owner)
    # Lock the field row so concurrent event writes serialize and cannot miss
    # each other's rows when hashing job_inputs.
    field = db.scalar(select(Field).where(Field.id == field_id).with_for_update())
    if field is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")

    demo_date = get_demo_date(db)
    first_day, _ = season_dates(OBSERVED_SEASON)
    if data.date < first_day or data.date > demo_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Action date must be between {first_day} and the demo date ({demo_date}).",
        )

    existing_count = db.scalar(
        select(func.count(FieldEvent.id)).where(FieldEvent.field_id == field_id)
    )
    if (existing_count or 0) >= MAX_EVENTS_PER_FIELD:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"A field can have at most {MAX_EVENTS_PER_FIELD} recorded actions.",
        )

    event = FieldEvent(
        field_id=field.id,
        created_by=user.id,
        type=data.type.value,
        date=data.date,
        amount=Decimal(f"{data.amount:.2f}"),
        unit=EVENT_UNITS[data.type],
    )
    db.add(event)
    db.flush()
    job_id = queue_field_job(db, field, demo_date)
    db.commit()
    db.refresh(event)

    return FieldEventCreated(
        **_to_read(event, user.email).model_dump(),
        job_id=job_id,
    )


@router.delete(
    "/{field_id}/events/{event_id}",
    response_model=FieldEventDeleted,
)
def delete_field_event(
    field_id: int,
    event_id: int,
    user: CurrentUser,
    db: DbSession,
) -> FieldEventDeleted:
    """Delete a recorded action from a field and queue an updated simulation."""
    require_role(field_id, user, db, FieldRole.owner)
    field = db.scalar(select(Field).where(Field.id == field_id).with_for_update())
    if field is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")

    event = db.scalar(
        select(FieldEvent).where(
            FieldEvent.id == event_id,
            FieldEvent.field_id == field_id,
        )
    )
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action not found")

    db.delete(event)
    db.flush()
    job_id = queue_field_job(db, field, get_demo_date(db))
    db.commit()
    return FieldEventDeleted(job_id=job_id)
