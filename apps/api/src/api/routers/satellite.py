"""Sentinel-2 indices of a field (S6-37)."""

from fastapi import APIRouter
from sqlalchemy import func, select

from api.auth.permissions import require_role
from api.db.models.field_member import FieldRole
from api.db.models.satellite_observation import SatelliteObservation
from api.routers.auth import CurrentUser, DbSession
from api.satellite.sentinel import MIN_CLEAR_FRACTION
from api.satellite.store import season_start, update_observations
from api.schemas.satellite import SatelliteObservationRead, SatelliteSeries
from api.settings import get_demo_date

router = APIRouter(prefix="/fields", tags=["satellite"])


@router.get("/{field_id}/satellite", response_model=SatelliteSeries)
def read_satellite(field_id: int, user: CurrentUser, db: DbSession) -> SatelliteSeries:
    """The clear Sentinel-2 dates of the field up to the demo date.

    Downloads the days that were not asked for yet first, so the first call
    for a field takes a few seconds.
    """
    field, _role = require_role(field_id, user, db, FieldRole.viewer)
    demo_date = get_demo_date(db)
    # Read before the download. It commits, and reading the expired field after
    # that fails when another request deleted the field meanwhile.
    first_day = season_start(field)
    complete = update_observations(db, field, demo_date)
    query = (
        select(SatelliteObservation)
        .where(
            SatelliteObservation.field_id == field_id,
            SatelliteObservation.date <= demo_date,
            SatelliteObservation.clear_fraction >= MIN_CLEAR_FRACTION,
            SatelliteObservation.ndvi.is_not(None),
        )
        .order_by(SatelliteObservation.date)
    )
    # Rows of an earlier season, or from before a sowing date that moved later
    if first_day is not None:
        query = query.where(SatelliteObservation.date >= first_day)
    # The newest download, cloudy days too: it says when the data was last
    # checked, also when the check found only clouds
    last_checked = db.scalar(
        select(func.max(SatelliteObservation.fetched_at)).where(
            SatelliteObservation.field_id == field_id
        )
    )
    return SatelliteSeries(
        updated_at=last_checked,
        complete=complete,
        observations=[
            SatelliteObservationRead(
                date=row.date,
                ndvi=row.ndvi,
                ndre=row.ndre,
                reci=row.reci,
                ndwi=row.ndwi,
            )
            for row in db.scalars(query)
        ],
    )
