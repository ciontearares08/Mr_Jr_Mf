"""Read stored Sentinel-2 observations for /overview and check consistency with APSIM LAI (S6-37).

This module never calls Copernicus: /overview must stay fast (NFR-01) and reads
only rows already stored in `satellite_observations` by `/fields/{id}/satellite`.

Consistency rule (deterministic, winter wheat):
- If there is no clear observation (clear_fraction >= MIN_CLEAR_FRACTION and
  ndvi is not None) in the current season up to `demo_date`, or the latest clear
  image is older than MAX_IMAGE_AGE_DAYS (21 days), consistency is
  `not_enough_data` and `stale=True`.
- Otherwise, look up the APSIM ensemble median LAI on `observed_on`.
- If simulated LAI is None or below MIN_LAI_FOR_CHECK (0.5 m²/m², pre-emergence
  or early seedling / post-senescence where bare soil dominates reflectance),
  consistency is `not_enough_data`.
- For an established canopy (LAI >= 0.5), expected canopy NDVI follows the
  standard exponential saturation curve for winter wheat:
      expected_ndvi(LAI) = NDVI_SOIL + (NDVI_MAX - NDVI_SOIL) * (1 - exp(-K_EXT * LAI))
  with NDVI_SOIL = 0.15, NDVI_MAX = 0.85, K_EXT = 0.6.
- If observed `mean_ndvi` is more than BEHIND_MODEL_NDVI_MARGIN (0.15) below
  `expected_ndvi(LAI)`, consistency is `behind_model`.
- Otherwise, consistency is `on_track`.
"""

import datetime as dt
import math
from collections.abc import Sequence

from geoalchemy2.shape import to_shape
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.db.models.satellite_observation import SatelliteObservation
from api.results import DayValues, range_on
from api.satellite.sentinel import MIN_CLEAR_FRACTION
from api.satellite.store import season_start
from api.schemas.overview import ConsistencyStatus, NdviLegendEntry, Satellite

# Maximum age of a clear Sentinel-2 image (relative to demo_date) to still be
# considered recent enough for a consistency check against the model.
MAX_IMAGE_AGE_DAYS = 21

# Minimum simulated LAI (m²/m²) needed to compare NDVI against canopy greenness.
# Below this threshold, bare soil reflectance dominates Sentinel-2 pixels.
MIN_LAI_FOR_CHECK = 0.5

# Exponential NDVI-vs-LAI curve parameters for winter wheat.
NDVI_SOIL = 0.15
NDVI_MAX = 0.85
K_EXT = 0.6

# Observed NDVI below expected_ndvi(LAI) by more than this margin flags behind_model.
BEHIND_MODEL_NDVI_MARGIN = 0.15

NDVI_LEGEND: tuple[NdviLegendEntry, ...] = (
    NdviLegendEntry(min=-1.0, max=0.2, color="#a50026", label="Bare or water"),
    NdviLegendEntry(min=0.2, max=0.4, color="#f46d43", label="Sparse"),
    NdviLegendEntry(min=0.4, max=0.6, color="#fee08b", label="Moderate"),
    NdviLegendEntry(min=0.6, max=0.8, color="#a6d96a", label="Dense"),
    NdviLegendEntry(min=0.8, max=1.0, color="#1a9850", label="Very dense"),
)


def expected_ndvi_for_lai(lai: float) -> float:
    """Expected Sentinel-2 NDVI for a winter wheat canopy of the given LAI."""
    clamped_lai = max(0.0, lai)
    return NDVI_SOIL + (NDVI_MAX - NDVI_SOIL) * (1.0 - math.exp(-K_EXT * clamped_lai))


def evaluate_consistency(
    mean_ndvi: float | None,
    observed_on: dt.date | None,
    demo_date: dt.date,
    simulated_lai: float | None,
) -> ConsistencyStatus:
    """Classify satellite canopy greenness against simulated APSIM LAI."""
    if mean_ndvi is None or observed_on is None:
        return ConsistencyStatus.not_enough_data
    age_days = (demo_date - observed_on).days
    if age_days < 0 or age_days > MAX_IMAGE_AGE_DAYS:
        return ConsistencyStatus.not_enough_data
    if simulated_lai is None or simulated_lai < MIN_LAI_FOR_CHECK:
        return ConsistencyStatus.not_enough_data
    expected = expected_ndvi_for_lai(simulated_lai)
    if mean_ndvi < expected - BEHIND_MODEL_NDVI_MARGIN:
        return ConsistencyStatus.behind_model
    return ConsistencyStatus.on_track


def field_image_bounds(field: Field) -> list[tuple[float, float]]:
    """Return [[south, west], [north, east]] bounding box for the field polygon."""
    minx, miny, maxx, maxy = to_shape(field.geom).bounds
    return [(miny, minx), (maxy, maxx)]


def _date_as_utc(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.min, tzinfo=dt.UTC)


def satellite_overview(
    db: Session,
    field: Field,
    demo_date: dt.date,
    series: Sequence[Sequence[DayValues]],
) -> Satellite | None:
    """Build Overview.satellite from already-stored Sentinel-2 observations.

    Returns None when no satellite observations are stored for this field in
    the current season up to `demo_date`. Never makes outbound HTTP calls.
    """
    first_day = season_start(field)

    latest_date_query = select(func.max(SatelliteObservation.date)).where(
        SatelliteObservation.field_id == field.id,
        SatelliteObservation.date <= demo_date,
    )
    if first_day is not None:
        latest_date_query = latest_date_query.where(
            SatelliteObservation.date >= first_day
        )
    latest_obs_date = db.scalar(latest_date_query)
    if latest_obs_date is None:
        return None

    clear_query = (
        select(SatelliteObservation)
        .where(
            SatelliteObservation.field_id == field.id,
            SatelliteObservation.date <= demo_date,
            SatelliteObservation.clear_fraction >= MIN_CLEAR_FRACTION,
            SatelliteObservation.ndvi.is_not(None),
        )
        .order_by(SatelliteObservation.date.desc())
        .limit(1)
    )
    if first_day is not None:
        clear_query = clear_query.where(SatelliteObservation.date >= first_day)
    latest_clear = db.scalar(clear_query)

    bounds = field_image_bounds(field)
    legend = list(NDVI_LEGEND)

    if latest_clear is None or latest_clear.ndvi is None:
        return Satellite(
            updated_at=_date_as_utc(latest_obs_date),
            stale=True,
            observed_on=None,
            mean_ndvi=None,
            consistency=ConsistencyStatus.not_enough_data,
            weakest_area=None,
            legend=legend,
            ndvi_image_url=None,
            true_color_image_url=None,
            image_bounds=bounds,
        )

    observed_on = latest_clear.date
    mean_ndvi = round(latest_clear.ndvi, 4)
    lai_range = range_on(series, observed_on, "lai")
    simulated_lai = lai_range.median if lai_range is not None else None
    stale = (demo_date - observed_on).days > MAX_IMAGE_AGE_DAYS
    consistency = evaluate_consistency(
        mean_ndvi=mean_ndvi,
        observed_on=observed_on,
        demo_date=demo_date,
        simulated_lai=simulated_lai,
    )

    return Satellite(
        updated_at=_date_as_utc(observed_on),
        stale=stale,
        observed_on=observed_on,
        mean_ndvi=mean_ndvi,
        consistency=consistency,
        weakest_area=None,
        legend=legend,
        # None until the per-pixel NDVI image route (PR #121) lands on main
        ndvi_image_url=None,
        true_color_image_url=None,
        image_bounds=bounds,
    )
