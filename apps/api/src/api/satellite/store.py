"""Keep the Sentinel-2 observations of a field up to the demo date (S6-37).

Each field remembers which days were asked for, as one range of days without
gaps: fields.satellite_checked_from to fields.satellite_checked_until (both
None until the first request). update_observations() only asks for the days
of the season that are outside that range, so a day is never downloaded twice.

The range only grows at its two ends:
- later days (the demo date moved on) are asked for oldest first,
- earlier days (the sowing date moved back) newest first,
so after every stored request the range is still one range without gaps.
When the season does not touch the range at all (a new season), the range
starts again at the season.

Each request covers at most sentinel.DAYS_PER_REQUEST days, and is stored and
committed before the next one. Storing a request is a compare-and-set: it only
happens while the field still has the outline and the checked range the
download started from, so a new outline from the demo seed, or another
instance that moved the range on, makes the download stop instead of storing
means of the wrong outline or days that do not join the range. A request that fails stops the download; the
range then ends at the last stored request, and the next call goes on from
there.

Every day with an image gets one row, a cloudy one too, so it is not asked for
again. The indices are stored for every day with band means, and the route
decides from clear_fraction which days are clear.
"""

import datetime as dt
import hashlib
import logging
import threading
import time
from collections.abc import Iterator

import httpx
from geoalchemy2.shape import to_shape
from shapely.geometry import Polygon
from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.db.models.field import Field
from api.db.models.satellite_ndvi_map import SatelliteNdviMap
from api.db.models.satellite_observation import SatelliteObservation
from api.satellite import indices, sentinel

logger = logging.getLogger(__name__)

# L2A images reach the archive within about a day. Days closer to today than
# this are not asked for yet, because a day that is asked for is never asked
# for again.
ARCHIVE_DELAY_DAYS = 2

# After a failed download the field waits this long before the next try, so a
# Copernicus outage or an empty quota does not cost a request per page view.
RETRY_AFTER_FAILURE_SECONDS = 10 * 60

ONE_DAY = dt.timedelta(days=1)

# Downloads that run in this process, and the fields that wait after a failure.
# The site runs at most 2 instances (deploy.sh), so two instances can still
# download the same field at once; the rows then meet in on_conflict_do_nothing.
_state_lock = threading.Lock()
_downloading: set[int] = set()
_retry_at: dict[int, float] = {}
_inflight_maps: dict[tuple[int, dt.date], threading.Event] = {}
_map_retry_at: dict[tuple[int, dt.date], float] = {}


class FieldDeletedError(Exception):
    """The field was deleted while a Copernicus download was in flight."""


def season_start(field: Field) -> dt.date | None:
    """The first day with images for the field: its sowing day or the start of
    its sowing window."""
    return field.sowing_date or field.sowing_window_start


def season_days(
    field: Field, demo_date: dt.date, today: dt.date
) -> tuple[dt.date, dt.date] | None:
    """The days to have images for: from the sowing to the demo date, but not
    the days the archive may not have yet. None when there are none."""
    start = season_start(field)
    end = min(demo_date, today - dt.timedelta(days=ARCHIVE_DELAY_DAYS))
    if start is None or start > end:
        return None
    return start, end


def _touches(days: tuple[dt.date, dt.date], checked: tuple[dt.date, dt.date]) -> bool:
    """True when the two ranges overlap or one starts the day after the other."""
    return days[0] <= checked[1] + ONE_DAY and days[1] >= checked[0] - ONE_DAY


def ranges_to_fetch(
    season: tuple[dt.date, dt.date],
    checked: tuple[dt.date, dt.date] | None,
) -> Iterator[tuple[dt.date, dt.date]]:
    """The requests for the days of the season outside the checked range, in
    the order that keeps the checked range without gaps."""
    start, end = season
    if checked is None or not _touches(season, checked):
        # Nothing asked yet, or a season that does not touch the range
        yield from sentinel.date_ranges(start, end)
        return
    checked_from, checked_until = checked
    if start < checked_from:
        # Newest first, so each request ends where the range starts
        yield from reversed(list(sentinel.date_ranges(start, checked_from - ONE_DAY)))
    if end > checked_until:
        yield from sentinel.date_ranges(checked_until + ONE_DAY, end)


def checked_after(
    checked: tuple[dt.date, dt.date] | None, request: tuple[dt.date, dt.date]
) -> tuple[dt.date, dt.date]:
    """The checked range after a stored request. A request that does not touch
    the range starts a new one (see ranges_to_fetch)."""
    if checked is None or not _touches(request, checked):
        return request
    return min(checked[0], request[0]), max(checked[1], request[1])


def observation_row(field_id: int, means: sentinel.BandMeans) -> dict:
    """A satellite_observations row, with the indices from the band means."""
    return {
        "field_id": field_id,
        "date": means.date,
        "clear_fraction": means.clear_fraction,
        **{band: getattr(means, band) for band in sentinel.BANDS},
        "ndvi": indices.ndvi(b8=means.b08, b4=means.b04),
        "ndre": indices.ndre(b8a=means.b8a, b5=means.b05),
        "reci": indices.reci(b8a=means.b8a, b5=means.b05),
        "ndwi": indices.ndwi(b8a=means.b8a, b11=means.b11),
    }


def _start_download(field_id: int) -> bool:
    """Mark the field as downloading. False when it already is, or when it
    waits after a failure."""
    with _state_lock:
        if field_id in _downloading or time.monotonic() < _retry_at.get(field_id, 0):
            return False
        _downloading.add(field_id)
        return True


def _end_download(field_id: int, failed: bool) -> None:
    with _state_lock:
        _downloading.discard(field_id)
        if failed:
            _retry_at[field_id] = time.monotonic() + RETRY_AFTER_FAILURE_SECONDS
        else:
            _retry_at.pop(field_id, None)


def update_observations(
    db: Session, field: Field, demo_date: dt.date, today: dt.date | None = None
) -> bool:
    """Download and store the days of the field's season that were not asked
    for yet. True when every day of the season is now asked for, False when
    the stored days still miss some.

    Does nothing without Copernicus credentials, while another request of this
    process downloads the same field, or for a while after a failed download.
    The transaction is committed before the first download, so no database
    connection waits on Copernicus, and the field object is expired after it.
    Failures are logged; the page then shows what is stored.
    """
    season = season_days(field, demo_date, today or dt.datetime.now(dt.UTC).date())
    if season is None:
        return True
    checked = None
    if field.satellite_checked_from and field.satellite_checked_until:
        checked = (field.satellite_checked_from, field.satellite_checked_until)
    ranges = list(ranges_to_fetch(season, checked))
    if not ranges:
        return True
    if not sentinel.ENABLED:
        return False
    # Read what the download needs, then end the transaction. Reading the
    # field after the commit would start a new one.
    field_id = field.id
    outline = field.geom
    polygon = to_shape(outline)
    db.commit()

    if not _start_download(field_id):
        return False
    failed = True
    complete = False
    try:
        for request in ranges:
            band_means = sentinel.fetch_band_means(polygon, *request)
            before = checked
            checked = checked_after(checked, request)
            # Store only while the field still has the outline and the checked
            # range this download started from. The demo seed may give it a
            # new outline (and clear the range) meanwhile, or another instance
            # may have moved the range on; then these means are not wanted.
            moved_on = db.execute(
                update(Field)
                .where(
                    Field.id == field_id,
                    Field.geom.ST_Equals(outline),
                    Field.satellite_checked_from.is_not_distinct_from(
                        before[0] if before else None
                    ),
                    Field.satellite_checked_until.is_not_distinct_from(
                        before[1] if before else None
                    ),
                )
                .values(
                    satellite_checked_from=checked[0],
                    satellite_checked_until=checked[1],
                )
                .execution_options(synchronize_session=False)
            ).rowcount
            if moved_on == 0:
                db.rollback()
                logger.info(
                    "Sentinel-2 download for field %s stopped: the field changed",
                    field_id,
                )
                break
            rows = [observation_row(field_id, means) for means in band_means]
            if rows:
                # Another instance may have stored a day already
                db.execute(
                    insert(SatelliteObservation).values(rows).on_conflict_do_nothing()
                )
            db.commit()
        else:
            complete = True
        failed = False
    except (sentinel.SentinelError, httpx.HTTPError) as error:
        logger.warning(
            "Sentinel-2 download for field %s failed, the stored days stay: %s",
            field_id,
            error,
        )
    except IntegrityError:
        # The field was deleted between the update and the insert
        db.rollback()
    finally:
        _end_download(field_id, failed)
    return complete


def outline_hash(polygon: Polygon) -> str:
    """Stable hash of the render version and field geometry for PNG caching."""
    return hashlib.sha256(
        f"{sentinel.NDVI_RENDER_VERSION}:".encode() + polygon.wkb
    ).hexdigest()


def get_or_fetch_ndvi_map(
    db: Session, field: Field, day: dt.date
) -> SatelliteNdviMap | None:
    """Return a cached or freshly downloaded per-pixel NDVI PNG for one date.

    Returns None when no fresh cached image exists and Copernicus downloads are
    disabled. Raises SentinelError or httpx.HTTPError when Copernicus fails or
    the field is in failure backoff.
    """
    field_id = field.id
    polygon = to_shape(field.geom)
    expected_hash = outline_hash(polygon)

    existing = db.get(SatelliteNdviMap, (field_id, day))
    if existing is not None and existing.outline_hash == expected_hash:
        return existing

    if not sentinel.ENABLED:
        return None

    # End the transaction before waiting on another download or calling Copernicus.
    db.commit()

    key = (field_id, day)
    wait_event: threading.Event | None = None
    own_event: threading.Event | None = None
    with _state_lock:
        if key in _inflight_maps:
            wait_event = _inflight_maps[key]
        elif time.monotonic() < _map_retry_at.get(key, 0):
            raise sentinel.SentinelError(
                "Copernicus NDVI map download is waiting after an earlier failure"
            )
        else:
            own_event = threading.Event()
            _inflight_maps[key] = own_event

    if wait_event is not None:
        # Owner may take up to 3 timeouts (token + POST + 401 retry).
        wait_event.wait(timeout=sentinel.REQUEST_TIMEOUT_SECONDS * 3)
        cached = db.get(SatelliteNdviMap, key)
        if cached is not None and cached.outline_hash == expected_hash:
            return cached
        raise sentinel.SentinelError("Concurrent NDVI map download did not succeed")

    failed = False
    try:
        png, width, height = sentinel.fetch_ndvi_png(polygon, day)
        stmt = (
            insert(SatelliteNdviMap)
            .values(
                field_id=field_id,
                date=day,
                outline_hash=expected_hash,
                png=png,
                width=width,
                height=height,
            )
            .on_conflict_do_update(
                index_elements=[SatelliteNdviMap.field_id, SatelliteNdviMap.date],
                set_={
                    "outline_hash": expected_hash,
                    "png": png,
                    "width": width,
                    "height": height,
                    "fetched_at": func.now(),
                },
            )
        )
        db.execute(stmt)
        db.commit()
        saved = db.get(SatelliteNdviMap, key)
        if saved is None:
            # Another request deleted the field (and its maps, ON DELETE
            # CASCADE) between the commit and this read
            raise FieldDeletedError(f"Field {field_id} was deleted")
        return saved
    except (sentinel.SentinelError, httpx.HTTPError) as error:
        failed = True
        logger.warning(
            "Sentinel-2 NDVI map download for field %s on %s failed: %s",
            field_id,
            day,
            error,
        )
        raise
    except IntegrityError as error:
        db.rollback()
        raise FieldDeletedError(f"Field {field_id} was deleted") from error
    finally:
        with _state_lock:
            _inflight_maps.pop(key, None)
            if failed:
                _map_retry_at[key] = time.monotonic() + RETRY_AFTER_FAILURE_SECONDS
            else:
                _map_retry_at.pop(key, None)
        if own_event is not None:
            own_event.set()
