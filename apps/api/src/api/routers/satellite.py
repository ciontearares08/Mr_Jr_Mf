"""Sentinel-2 indices and per-pixel NDVI maps of a field (S6-37)."""

import datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from sqlalchemy import func, select

from api.auth.permissions import require_role
from api.db.models.field_member import FieldRole
from api.db.models.satellite_observation import SatelliteObservation
from api.routers.auth import CurrentUser, DbSession
from api.satellite import sentinel
from api.satellite.sentinel import MIN_CLEAR_FRACTION, SentinelError
from api.satellite.store import (
    FieldDeletedError,
    get_or_fetch_ndvi_map,
    season_start,
    update_observations,
)
from api.schemas.satellite import (
    NdviRampStop,
    SatelliteObservationRead,
    SatelliteSeries,
)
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
        ndvi_map_available=sentinel.ENABLED,
        ndvi_ramp=[
            NdviRampStop(value=value, color=color)
            for value, color in sentinel.NDVI_RAMP
        ],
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


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    for raw in if_none_match.split(","):
        candidate = raw.strip()
        if candidate == "*":
            return True
        if candidate.startswith("W/"):
            candidate = candidate[2:].strip()
        if candidate == etag:
            return True
    return False


@router.get(
    "/{field_id}/satellite/ndvi-map",
    responses={
        200: {"content": {"image/png": {}}},
        304: {"description": "Cached NDVI map has not changed"},
        404: {"description": "No clear satellite observation for that date"},
        502: {"description": "Copernicus download failed"},
        503: {"description": "Copernicus downloads are disabled"},
    },
)
def read_ndvi_map(
    field_id: int,
    user: CurrentUser,
    db: DbSession,
    date: Annotated[
        datetime.date, Query(description="Clear observation date (YYYY-MM-DD)")
    ],
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    """Per-pixel Sentinel-2 NDVI PNG clipped to the field in EPSG:3857."""
    field, _role = require_role(field_id, user, db, FieldRole.viewer)
    demo_date = get_demo_date(db)
    first_day = season_start(field)

    obs_query = select(SatelliteObservation).where(
        SatelliteObservation.field_id == field_id,
        SatelliteObservation.date == date,
        SatelliteObservation.date <= demo_date,
        SatelliteObservation.clear_fraction >= MIN_CLEAR_FRACTION,
        SatelliteObservation.ndvi.is_not(None),
    )
    if first_day is not None:
        obs_query = obs_query.where(SatelliteObservation.date >= first_day)
    if db.scalar(obs_query) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No clear satellite observation for that date",
        )

    try:
        ndvi_map = get_or_fetch_ndvi_map(db, field, date)
    except FieldDeletedError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Field not found",
        ) from error
    except (SentinelError, httpx.HTTPError) as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not download the NDVI map from Copernicus",
        ) from error

    if ndvi_map is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sentinel-2 downloads are disabled",
        )

    etag = f'"{ndvi_map.outline_hash[:16]}-{date.isoformat()}"'
    headers = {
        "Cache-Control": "private, no-cache",
        "ETag": etag,
    }
    if _etag_matches(if_none_match, etag):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(content=ndvi_map.png, media_type="image/png", headers=headers)
