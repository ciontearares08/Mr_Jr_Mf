from fastapi import APIRouter, Response, status
from geoalchemy2.shape import from_shape, to_shape
from shapely.geometry import mapping
from sqlalchemy import select

from api.auth.permissions import require_role
from api.db.models.field import Field
from api.db.models.field_member import FieldMember, FieldRole
from api.geometry import area_ha
from api.jobs.field_jobs import queue_field_job
from api.routers.auth import CurrentUser, DbSession, VerifiedUser
from api.schemas.common import GeoJSONPolygon
from api.schemas.field import (
    FieldCreate,
    FieldCreated,
    FieldRead,
    FieldUpdate,
    SowingWindow,
)
from api.settings import get_demo_date
from api.weather.grid import cell_for_geometry
from api.weather.stations import wind_station_or_none

router = APIRouter(prefix="/fields", tags=["fields"])


def to_read(field: Field, role: FieldRole) -> FieldRead:
    window = None
    # The database CHECK makes sure that both dates are set or neither is.
    if field.sowing_window_start is not None and field.sowing_window_end is not None:
        window = SowingWindow(
            start=field.sowing_window_start, end=field.sowing_window_end
        )
    return FieldRead(
        id=field.id,
        name=field.name,
        geometry=GeoJSONPolygon.model_validate(mapping(to_shape(field.geom))),
        area_ha=field.area_ha,
        sowing_date=field.sowing_date,
        sowing_window=window,
        role=role,
    )


@router.post("", response_model=FieldCreated, status_code=status.HTTP_201_CREATED)
def create_field(data: FieldCreate, user: VerifiedUser, db: DbSession) -> FieldCreated:
    # Only a confirmed user creates fields (S9-04). Registering takes over an
    # account that nobody confirmed within 24 hours, and that account must have
    # no fields to hand over to whoever registers the address next.
    polygon = data.geometry.shape
    window = data.sowing_window
    field = Field(
        name=data.name,
        geom=from_shape(polygon, srid=4326),
        area_ha=area_ha(polygon),
        cell_id=cell_for_geometry(polygon),
        wind_station_id=wind_station_or_none(polygon),
        sowing_date=data.sowing_date,
        sowing_window_start=window.start if window else None,
        sowing_window_end=window.end if window else None,
    )
    db.add(field)
    db.flush()  # Assigns field.id so the member row can point to it.
    db.add(FieldMember(field_id=field.id, user_id=user.id, role=FieldRole.owner))
    # The worker runs the first simulation and loads the weather it needs
    job_id = queue_field_job(db, field, get_demo_date(db))
    # Build the response before commit() expires the field, so that it is not
    # loaded again from the database.
    result = FieldCreated(**to_read(field, FieldRole.owner).model_dump(), job_id=job_id)
    db.commit()
    return result


@router.get("", response_model=list[FieldRead])
def list_fields(user: CurrentUser, db: DbSession) -> list[FieldRead]:
    rows = db.execute(
        select(Field, FieldMember.role)
        .join(FieldMember)
        .where(FieldMember.user_id == user.id)
        .order_by(Field.id.desc())  # Newest first.
    )
    return [to_read(field, role) for field, role in rows]


@router.get("/{field_id}", response_model=FieldRead)
def read_field(field_id: int, user: CurrentUser, db: DbSession) -> FieldRead:
    field, role = require_role(field_id, user, db, FieldRole.viewer)
    return to_read(field, role)


@router.patch("/{field_id}", response_model=FieldRead)
def update_field(
    field_id: int,
    data: FieldUpdate,
    user: CurrentUser,
    db: DbSession,
) -> FieldRead:
    field, role = require_role(field_id, user, db, FieldRole.owner)

    sowing_changed = False

    if "name" in data.model_fields_set and data.name is not None:
        field.name = data.name

    if "sowing_date" in data.model_fields_set and data.sowing_date is not None:
        field.sowing_date = data.sowing_date
        field.sowing_window_start = None
        field.sowing_window_end = None
        sowing_changed = True
    elif "sowing_window" in data.model_fields_set and data.sowing_window is not None:
        field.sowing_window_start = data.sowing_window.start
        field.sowing_window_end = data.sowing_window.end
        field.sowing_date = None
        sowing_changed = True

    if sowing_changed:
        # The pages show the job for the current inputs, so a new sowing needs
        # a new job. A job with the same inputs is reused (see api.jobs.queue).
        queue_field_job(db, field, get_demo_date(db))

    result = to_read(field, role)
    db.commit()
    return result


@router.delete("/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_field(field_id: int, user: CurrentUser, db: DbSession) -> Response:
    field, _role = require_role(field_id, user, db, FieldRole.owner)
    db.delete(field)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
