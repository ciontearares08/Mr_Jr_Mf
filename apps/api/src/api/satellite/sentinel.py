"""Download Sentinel-2 band means for one field from the Copernicus Data Space (S6-37).

The Statistical API of the Copernicus Data Space Ecosystem (Sentinel Hub)
averages the L2A surface reflectance of B4, B5, B8, B8A and B11 over the field
polygon, once per day that has an image. The indices are computed from these
means in api.satellite.indices.

Clouds: the evalscript leaves out every pixel that the L2A scene classification
(SCL) marks as no data, saturated, cloud shadow, cloud, cirrus or snow. The
response then says how many pixels were left, and a date counts as clear when
at least MIN_CLEAR_FRACTION of the field's pixels were left.

The API needs an OAuth client from the Sentinel Hub dashboard of the Copernicus
Data Space (https://shapps.dataspace.copernicus.eu/dashboard/, User settings).
Without COPERNICUS_CLIENT_ID nothing is downloaded and the app only shows what
is stored.
"""

import datetime as dt
import logging
import math
import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx
import shapely
from pyproj import Transformer
from shapely import contains_xy
from shapely.geometry import Polygon, mapping

TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu"
    "/auth/realms/CDSE/protocol/openid-connect/token"
)
STATISTICS_URL = "https://sh.dataspace.copernicus.eu/statistics/v1"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"

logger = logging.getLogger(__name__)

CLIENT_ID = os.environ.get("COPERNICUS_CLIENT_ID", "").strip()
CLIENT_SECRET = os.environ.get("COPERNICUS_CLIENT_SECRET", "").strip()
ENABLED = bool(CLIENT_ID and CLIENT_SECRET)

# B5, B8A and B11 are 20 m bands, so the means are taken on a 20 m grid. B4 and
# B8 (10 m) are resampled to it.
RESOLUTION_M = 20
# B4 and B8 are native 10 m bands used for per-pixel NDVI maps.
NDVI_RESOLUTION_M = 10
NDVI_UPSAMPLE_FACTOR = 4
NDVI_MIN_LONG_SIDE_PX = 64
NDVI_MAX_LONG_SIDE_PX = 1024
NDVI_MIN_SHORT_SIDE_PX = 16
NDVI_RENDER_VERSION = "v2"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# Earth-to-straw-to-leaf-to-forest NDVI color ramp shared between the Process
# API evalscript and the web client's legend and fallback polygon fill.
NDVI_RAMP: tuple[tuple[float, str], ...] = (
    (-0.20, "#5f6f7a"),
    (0.00, "#7f5f3f"),
    (0.10, "#9c7a4f"),
    (0.20, "#bfa064"),
    (0.30, "#d4c27a"),
    (0.40, "#b9c46a"),
    (0.50, "#8fb35a"),
    (0.60, "#62994a"),
    (0.70, "#3f833f"),
    (0.80, "#276b35"),
    (0.90, "#15532a"),
    (1.00, "#0b3d1f"),
)

# WGS84 / UTM zone 32N covers all of Denmark except Bornholm, where the error
# of one zone off is small next to a 20 m pixel.
UTM_CRS = "EPSG:32632"
UTM_CRS_URL = "http://www.opengis.net/def/crs/EPSG/0/32632"
_TO_UTM = Transformer.from_crs("EPSG:4326", UTM_CRS, always_xy=True)

# Web Mercator matches Leaflet's ImageOverlay projection, avoiding the meridian
# convergence rotation that a UTM raster would have on a Mercator basemap.
MERCATOR_CRS = "EPSG:3857"
MERCATOR_CRS_URL = "http://www.opengis.net/def/crs/EPSG/0/3857"
_TO_MERCATOR = Transformer.from_crs("EPSG:4326", MERCATOR_CRS, always_xy=True)

# The share of the field that must be free of clouds for a date to count.
# SCL misses some thin cloud and cloud edges, so a mostly cloudy date gives
# wrong means even after the mask.
MIN_CLEAR_FRACTION = 0.9

# Days per request. A season is about 300 days, so one field takes 4 requests
# the first time and one small request after that.
DAYS_PER_REQUEST = 90
# The page waits for the download, so a slow answer fails rather than hangs
REQUEST_TIMEOUT_SECONDS = 30
# A token lives for about 10 minutes. Get a new one this long before it ends.
TOKEN_MARGIN_SECONDS = 60

# The band order of the evalscript's output, and the names used in this module
BANDS = ("b04", "b05", "b08", "b8a", "b11")

EVALSCRIPT = """//VERSION=3
// SCL classes left out: 0 no data, 1 saturated or defective, 3 cloud shadow,
// 8 cloud medium probability, 9 cloud high probability, 10 thin cirrus, 11 snow
const MASKED = [0, 1, 3, 8, 9, 10, 11];

function setup() {
  return {
    input: [{ bands: ["B04", "B05", "B08", "B8A", "B11", "SCL", "dataMask"] }],
    output: [
      { id: "reflectance", bands: 5, sampleType: "FLOAT32" },
      { id: "dataMask", bands: 1 },
    ],
  };
}

function evaluatePixel(s) {
  const clear = s.dataMask === 1 && MASKED.indexOf(s.SCL) === -1;
  return {
    reflectance: [s.B04, s.B05, s.B08, s.B8A, s.B11],
    dataMask: [clear ? 1 : 0],
  };
}
"""


class SentinelError(Exception):
    """The Copernicus Data Space answered with an error or an unexpected body."""


@dataclass(frozen=True)
class BandMeans:
    """The mean reflectance of the clear pixels of a field on one date.

    The bands are None when no pixel of the field was clear.
    """

    date: dt.date
    clear_fraction: float
    b04: float | None
    b05: float | None
    b08: float | None
    b8a: float | None
    b11: float | None

    @property
    def is_clear(self) -> bool:
        return self.clear_fraction >= MIN_CLEAR_FRACTION


def to_utm(polygon: Polygon) -> Polygon:
    """The WGS84 (lon, lat) polygon in UTM zone 32N meters."""
    # interleaved=False hands pyproj the x and the y coordinates as two arrays
    return shapely.transform(polygon, _TO_UTM.transform, interleaved=False)


def to_mercator(polygon: Polygon) -> Polygon:
    """The WGS84 (lon, lat) polygon in Web Mercator (EPSG:3857)."""
    return shapely.transform(polygon, _TO_MERCATOR.transform, interleaved=False)


def ndvi_image_size(polygon: Polygon) -> tuple[int, int]:
    """Output (width, height) in pixels for a 3857 NDVI PNG of the polygon.

    Uses the UTM ground extent to pick a crisp resolution (4x the native 10 m
    pixel count, clamped to 64..1024 px on the long side) and preserves the
    EPSG:3857 bounding-box aspect ratio so pixels stay square on Leaflet.
    """
    utm_min_x, utm_min_y, utm_max_x, utm_max_y = to_utm(polygon).bounds
    native_long = max(
        1,
        math.ceil((utm_max_x - utm_min_x) / NDVI_RESOLUTION_M),
        math.ceil((utm_max_y - utm_min_y) / NDVI_RESOLUTION_M),
    )
    long_side = max(
        NDVI_MIN_LONG_SIDE_PX,
        min(NDVI_MAX_LONG_SIDE_PX, native_long * NDVI_UPSAMPLE_FACTOR),
    )
    merc_min_x, merc_min_y, merc_max_x, merc_max_y = to_mercator(polygon).bounds
    merc_w = max(1e-6, merc_max_x - merc_min_x)
    merc_h = max(1e-6, merc_max_y - merc_min_y)
    if merc_w >= merc_h:
        width = long_side
        height = max(NDVI_MIN_SHORT_SIDE_PX, round(long_side * (merc_h / merc_w)))
    else:
        height = long_side
        width = max(NDVI_MIN_SHORT_SIDE_PX, round(long_side * (merc_w / merc_h)))
    return width, height


def _hex_to_unit_rgb(color: str) -> str:
    hex_digits = color.lstrip("#")
    r = int(hex_digits[0:2], 16) / 255
    g = int(hex_digits[2:4], 16) / 255
    b = int(hex_digits[4:6], 16) / 255
    return f"[{r:.4f}, {g:.4f}, {b:.4f}]"


def ndvi_evalscript() -> str:
    """Process API v3 evalscript returning a colored RGBA NDVI image.

    Reads B04/B08 from the bilinear-upsampled `bands` input for smooth natural
    gradients and SCL/dataMask from the nearest-neighbor `mask` input so
    categorical cloud classes are never blended.
    """
    stops = ", ".join(f"{value:.2f}" for value, _ in NDVI_RAMP)
    colors = ", ".join(_hex_to_unit_rgb(color) for _, color in NDVI_RAMP)
    return f"""//VERSION=3
const MASKED = [0, 1, 3, 8, 9, 10, 11];
const STOPS = [{stops}];
const COLORS = [{colors}];

function setup() {{
  return {{
    input: [
      {{ datasource: "bands", bands: ["B04", "B08"] }},
      {{ datasource: "mask", bands: ["SCL", "dataMask"] }},
    ],
    output: {{ bands: 4, sampleType: "AUTO" }},
  }};
}}

function evaluatePixel(samples) {{
  const b = samples.bands[0];
  const m = samples.mask[0];
  if (!b || !m || m.dataMask !== 1 || MASKED.indexOf(m.SCL) !== -1) {{
    return [0, 0, 0, 0];
  }}
  const denom = b.B08 + b.B04;
  if (denom <= 0) {{
    return [0, 0, 0, 0];
  }}
  const ndvi = (b.B08 - b.B04) / denom;
  const rgb = colorBlend(ndvi, STOPS, COLORS);
  return [rgb[0], rgb[1], rgb[2], 1];
}}
"""


def ndvi_process_request(polygon: Polygon, day: dt.date) -> tuple[dict, int, int]:
    """Build the Process API request body and (width, height) for one day."""
    polygon_mercator = to_mercator(polygon)
    width, height = ndvi_image_size(polygon)
    next_day = day + dt.timedelta(days=1)
    data_filter = {
        "timeRange": {
            "from": f"{day.isoformat()}T00:00:00Z",
            "to": f"{next_day.isoformat()}T00:00:00Z",
        },
        "mosaickingOrder": "leastCC",
    }
    body = {
        "input": {
            "bounds": {
                "geometry": mapping(polygon_mercator),
                "properties": {"crs": MERCATOR_CRS_URL},
            },
            "data": [
                {
                    "id": "bands",
                    "type": "sentinel-2-l2a",
                    "dataFilter": data_filter,
                    "processing": {"upsampling": "BILINEAR"},
                },
                {
                    "id": "mask",
                    "type": "sentinel-2-l2a",
                    "dataFilter": data_filter,
                    "processing": {"upsampling": "NEAREST"},
                },
            ],
        },
        "output": {
            "width": width,
            "height": height,
            "responses": [{"identifier": "default", "format": {"type": "image/png"}}],
        },
        "evalscript": ndvi_evalscript(),
    }
    return body, width, height


# The largest pixel grid that field_pixels builds: 250,000 pixels of 20 m are
# a box of 10 x 10 km
MAX_GRID_PIXELS = 250_000


def field_pixels(polygon_utm: Polygon) -> int:
    """How many 20 m pixels of the field's bounding box have their center in
    the field, as the Statistical API counts them. At least 1.

    The clear fraction is measured against this count and not against the
    area, because on a small field the edge pixels make the two differ.
    """
    min_x, min_y, max_x, max_y = polygon_utm.bounds
    columns = math.ceil((max_x - min_x) / RESOLUTION_M)
    rows = math.ceil((max_y - min_y) / RESOLUTION_M)
    # A very large box would need too much memory for the pixel grid, so count
    # by area instead. The edge pixels do not matter on a field that large.
    if columns * rows > MAX_GRID_PIXELS:
        return max(1, round(polygon_utm.area / (RESOLUTION_M**2)))
    xs = [min_x + (i + 0.5) * RESOLUTION_M for i in range(columns)] * rows
    ys = [max_y - (j + 0.5) * RESOLUTION_M for j in range(rows) for _ in range(columns)]
    return max(1, int(contains_xy(polygon_utm, xs, ys).sum()))


def date_ranges(
    start: dt.date, end: dt.date, days: int = DAYS_PER_REQUEST
) -> Iterator[tuple[dt.date, dt.date]]:
    """Split start to end (both included) into ranges of at most `days` days."""
    while start <= end:
        last = min(start + dt.timedelta(days=days - 1), end)
        yield start, last
        start = last + dt.timedelta(days=1)


def statistics_request(polygon_utm: Polygon, start: dt.date, end: dt.date) -> dict:
    """The Statistical API request for one mean per day from start to end."""
    return {
        "input": {
            "bounds": {
                "geometry": mapping(polygon_utm),
                "properties": {"crs": UTM_CRS_URL},
            },
            "data": [{"type": "sentinel-2-l2a"}],
        },
        "aggregation": {
            "timeRange": {
                "from": f"{start.isoformat()}T00:00:00Z",
                # The end of the range is not included, so ask up to the next day
                "to": f"{(end + dt.timedelta(days=1)).isoformat()}T00:00:00Z",
            },
            "aggregationInterval": {"of": "P1D"},
            "evalscript": EVALSCRIPT,
            "resx": RESOLUTION_M,
            "resy": RESOLUTION_M,
        },
    }


def _number(value: Any) -> float | None:
    """A mean from the response. The API writes "NaN" when no pixel was clear."""
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def parse_statistics(body: dict, pixels: int) -> list[BandMeans]:
    """One BandMeans per day in a Statistical API response.

    pixels is the field's pixel count (field_pixels). The clear fraction is the
    clear pixels over it, cut to 1 in case the API counts an edge pixel more.

    A day with an error is left out and logged, and the other days are kept.
    Raising here would fail the whole range each time, so one day that always
    fails would stop every later day of the field. The day is not asked again.
    """
    # PARTIAL means some days have an error, which the loop below leaves out
    if body.get("status") not in (None, "OK", "PARTIAL"):
        raise SentinelError(f"Statistical API status {body.get('status')!r}")
    # If every day failed, the range is not marked as checked, so it is asked
    # again after the wait instead of being left out for good
    data = body.get("data") or []
    if body.get("status") == "PARTIAL" and all("error" in i for i in data):
        raise SentinelError("Statistical API status 'PARTIAL': every day failed")
    result = []
    for interval in body.get("data", []):
        if "error" in interval:
            logger.warning(
                "Statistical API left out %s: %s",
                interval.get("interval", {}).get("from", "a day"),
                interval["error"],
            )
            continue
        day = dt.date.fromisoformat(interval["interval"]["from"][:10])
        bands = interval["outputs"]["reflectance"]["bands"]
        stats = [bands[f"B{i}"]["stats"] for i in range(len(BANDS))]
        clear_pixels = stats[0]["sampleCount"] - stats[0]["noDataCount"]
        clear_fraction = min(1.0, clear_pixels / pixels)
        means = [_number(s.get("mean")) if clear_pixels > 0 else None for s in stats]
        result.append(BandMeans(day, clear_fraction, *means))
    return result


class _Token:
    """The OAuth access token, shared by all requests of this process."""

    def __init__(self) -> None:
        self._value = ""
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def get(self, client: httpx.Client) -> str:
        with self._lock:
            if time.monotonic() < self._expires_at - TOKEN_MARGIN_SECONDS:
                return self._value
            response = client.post(
                TOKEN_URL,
                data={
                    "grant_type": "client_credentials",
                    "client_id": CLIENT_ID,
                    "client_secret": CLIENT_SECRET,
                },
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            if response.status_code != 200:
                raise SentinelError(
                    f"Copernicus sign-in failed ({response.status_code}). "
                    "Check COPERNICUS_CLIENT_ID and COPERNICUS_CLIENT_SECRET."
                )
            try:
                token = response.json()
                self._value = token["access_token"]
                lifetime = float(token.get("expires_in", 300))
            except (KeyError, TypeError, ValueError) as error:
                raise SentinelError("Unexpected Copernicus sign-in response") from error
            self._expires_at = time.monotonic() + lifetime
            return self._value

    def clear(self) -> None:
        with self._lock:
            self._expires_at = 0.0


_token = _Token()


def fetch_band_means(
    polygon: Polygon,
    start: dt.date,
    end: dt.date,
    client: httpx.Client | None = None,
) -> list[BandMeans]:
    """The band means of every day with an image from start to end (both
    included), in one request. Use date_ranges() to keep each request short.

    polygon is the field in WGS84 (lon, lat). Raises SentinelError or
    httpx.HTTPError when the request fails.
    """
    owns_client = client is None
    client = client or httpx.Client()
    try:
        polygon_utm = to_utm(polygon)
        request = statistics_request(polygon_utm, start, end)
        for attempt in range(2):
            response = client.post(
                STATISTICS_URL,
                json=request,
                headers={"Authorization": f"Bearer {_token.get(client)}"},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            if response.status_code != 401 or attempt == 1:
                break
            # The token ended early. Sign in again and send the request once
            # more, so the field does not wait as after a failed download.
            _token.clear()
        if response.status_code != 200:
            raise SentinelError(
                f"Statistical API answered {response.status_code}: "
                f"{response.text[:300]}"
            )
        try:
            return parse_statistics(response.json(), field_pixels(polygon_utm))
        except (KeyError, TypeError, ValueError) as error:
            raise SentinelError(
                f"Unexpected Statistical API response: {error!r}"
            ) from error
    finally:
        if owns_client:
            client.close()


def fetch_ndvi_png(
    polygon: Polygon,
    day: dt.date,
    client: httpx.Client | None = None,
) -> tuple[bytes, int, int]:
    """Download a per-pixel NDVI PNG for one clear date, clipped to polygon.

    polygon is the field in WGS84 (lon, lat). Returns (png_bytes, width, height).
    Raises SentinelError or httpx.HTTPError when the request fails.
    """
    owns_client = client is None
    client = client or httpx.Client()
    try:
        request_body, width, height = ndvi_process_request(polygon, day)
        for attempt in range(2):
            response = client.post(
                PROCESS_URL,
                json=request_body,
                headers={
                    "Authorization": f"Bearer {_token.get(client)}",
                    "Accept": "image/png",
                },
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            if response.status_code != 401 or attempt == 1:
                break
            _token.clear()
        if response.status_code != 200:
            raise SentinelError(
                f"Process API answered {response.status_code}: {response.text[:300]}"
            )
        content = response.content
        if not content.startswith(PNG_MAGIC):
            raise SentinelError("Process API did not return a PNG image")
        return content, width, height
    finally:
        if owns_client:
            client.close()
