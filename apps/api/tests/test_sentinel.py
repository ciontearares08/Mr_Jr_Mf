"""Tests of the Copernicus Data Space client. No request leaves the test: the
HTTP calls go to an httpx.MockTransport."""

import datetime as dt
import json

import httpx
import pytest
from shapely.geometry import Polygon

from api.satellite import sentinel
from api.satellite.sentinel import BandMeans, SentinelError

# About 28 ha on Amager, the demo field
FIELD = Polygon(
    [
        (12.5550, 55.6350),
        (12.5640, 55.6350),
        (12.5640, 55.6395),
        (12.5550, 55.6395),
        (12.5550, 55.6350),
    ]
)
PIXELS = 700  # 20 m pixels in the field


def band_stats(mean: float | str, samples: int, no_data: int) -> dict:
    return {
        "stats": {
            "min": mean,
            "max": mean,
            "mean": mean,
            "stDev": 0.0,
            "sampleCount": samples,
            "noDataCount": no_data,
        }
    }


def interval(day: str, means: list, samples: int = 1000, no_data: int = 300) -> dict:
    next_day = dt.date.fromisoformat(day) + dt.timedelta(days=1)
    return {
        "interval": {"from": f"{day}T00:00:00Z", "to": f"{next_day}T00:00:00Z"},
        "outputs": {
            "reflectance": {
                "bands": {
                    f"B{i}": band_stats(mean, samples, no_data)
                    for i, mean in enumerate(means)
                }
            }
        },
    }


CLEAR_MEANS = [0.05, 0.10, 0.40, 0.42, 0.20]


def test_a_clear_day_has_all_band_means() -> None:
    # 1000 pixels in the box, 300 outside the field or cloudy: all 700 are clear
    body = {"data": [interval("2026-05-04", CLEAR_MEANS)], "status": "OK"}

    [means] = sentinel.parse_statistics(body, PIXELS)

    assert means == BandMeans(dt.date(2026, 5, 4), 1.0, *CLEAR_MEANS)
    assert means.is_clear


def test_a_day_under_clouds_has_no_means() -> None:
    # The API writes "NaN" when the mask left no pixel
    body = {"data": [interval("2026-05-06", ["NaN"] * 5, no_data=1000)]}

    [means] = sentinel.parse_statistics(body, PIXELS)

    assert means.clear_fraction == 0
    assert means.b04 is None
    assert not means.is_clear


def test_a_partly_cloudy_day_is_not_clear() -> None:
    # 350 of the field's 700 pixels are clear
    body = {"data": [interval("2026-05-08", CLEAR_MEANS, no_data=650)]}

    [means] = sentinel.parse_statistics(body, PIXELS)

    assert means.clear_fraction == pytest.approx(0.5)
    assert means.b08 == 0.40
    assert not means.is_clear


def test_a_failed_day_is_left_out_and_the_other_days_are_kept() -> None:
    # A day that always fails must not stop the days after it
    body = {
        "data": [
            {"interval": {"from": "2026-05-04T00:00:00Z"}, "error": "x"},
            interval("2026-05-06", CLEAR_MEANS),
        ],
        # What the Statistical API answers when some days have an error
        "status": "PARTIAL",
    }

    means = sentinel.parse_statistics(body, PIXELS)

    assert [m.date for m in means] == [dt.date(2026, 5, 6)]


def test_a_partial_answer_where_every_day_failed_raises() -> None:
    # Otherwise the whole range would be marked as checked with no day
    body = {
        "data": [{"interval": {"from": "2026-05-04T00:00:00Z"}, "error": "x"}],
        "status": "PARTIAL",
    }

    with pytest.raises(SentinelError, match="PARTIAL"):
        sentinel.parse_statistics(body, PIXELS)


def test_a_failed_response_raises() -> None:
    body = {"data": [], "status": "FAILED"}

    with pytest.raises(SentinelError, match="FAILED"):
        sentinel.parse_statistics(body, PIXELS)


def test_date_ranges_cover_every_day_once() -> None:
    ranges = list(
        sentinel.date_ranges(dt.date(2026, 1, 1), dt.date(2026, 1, 10), days=4)
    )

    assert ranges == [
        (dt.date(2026, 1, 1), dt.date(2026, 1, 4)),
        (dt.date(2026, 1, 5), dt.date(2026, 1, 8)),
        (dt.date(2026, 1, 9), dt.date(2026, 1, 10)),
    ]


def test_the_request_includes_the_last_day() -> None:
    request = sentinel.statistics_request(
        sentinel.to_utm(FIELD), dt.date(2026, 3, 1), dt.date(2026, 3, 31)
    )

    time_range = request["aggregation"]["timeRange"]
    assert time_range == {"from": "2026-03-01T00:00:00Z", "to": "2026-04-01T00:00:00Z"}
    assert request["aggregation"]["resx"] == 20
    # UTM meters, so the polygon is about 28 ha there too
    utm = Polygon(request["input"]["bounds"]["geometry"]["coordinates"][0])
    assert utm.area == pytest.approx(283_000, rel=0.05)


def test_field_pixels_counts_the_pixel_centers_inside_the_field() -> None:
    # 100 m square on the 20 m grid: 5 x 5 pixels
    square = Polygon([(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)])
    # A triangle of half the square: the 10 pixels below the diagonal
    triangle = Polygon([(0, 0), (100, 0), (100, 100), (0, 0)])

    assert sentinel.field_pixels(square) == 25
    assert sentinel.field_pixels(triangle) == 10


def test_field_pixels_counts_by_area_when_the_grid_is_too_large() -> None:
    # 20 x 20 km: 1,000 x 1,000 pixels, more than MAX_GRID_PIXELS
    side = 20_000
    huge = Polygon([(0, 0), (side, 0), (side, side), (0, side), (0, 0)])

    assert sentinel.field_pixels(huge) == 1_000_000


@pytest.fixture
def credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sentinel, "CLIENT_ID", "sh-test")
    monkeypatch.setattr(sentinel, "CLIENT_SECRET", "secret")
    monkeypatch.setattr(sentinel, "_token", sentinel._Token())


def test_fetch_signs_in_once_for_several_requests(credentials: None) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 600})
        assert request.headers["Authorization"] == "Bearer t"
        start = json.loads(request.content)["aggregation"]["timeRange"]["from"][:10]
        return httpx.Response(200, json={"data": [interval(start, CLEAR_MEANS)]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = sentinel.fetch_band_means(
            FIELD, dt.date(2026, 1, 1), dt.date(2026, 3, 31), client
        )
        second = sentinel.fetch_band_means(
            FIELD, dt.date(2026, 4, 1), dt.date(2026, 6, 1), client
        )

    # One sign-in, then one request per call
    assert len(calls) == 3
    assert [m.date for m in first + second] == [
        dt.date(2026, 1, 1),
        dt.date(2026, 4, 1),
    ]


def test_fetch_raises_when_the_api_refuses(credentials: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 600})
        return httpx.Response(429, text="Too many requests")

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(SentinelError, match="429"),
    ):
        sentinel.fetch_band_means(
            FIELD, dt.date(2026, 5, 1), dt.date(2026, 5, 2), client
        )


def test_a_token_that_ended_early_is_replaced_once(credentials: None) -> None:
    tokens = iter(["old", "new"])
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            calls.append("token")
            return httpx.Response(
                200, json={"access_token": next(tokens), "expires_in": 600}
            )
        calls.append(request.headers["Authorization"])
        if request.headers["Authorization"] == "Bearer old":
            return httpx.Response(401, text="Token expired")
        return httpx.Response(200, json={"data": [interval("2026-05-01", CLEAR_MEANS)]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        means = sentinel.fetch_band_means(
            FIELD, dt.date(2026, 5, 1), dt.date(2026, 5, 2), client
        )

    assert calls == ["token", "Bearer old", "token", "Bearer new"]
    assert [m.date for m in means] == [dt.date(2026, 5, 1)]


def test_a_second_401_raises(credentials: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 600})
        return httpx.Response(401, text="Unauthorized")

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(SentinelError, match="401"),
    ):
        sentinel.fetch_band_means(
            FIELD, dt.date(2026, 5, 1), dt.date(2026, 5, 2), client
        )


def test_wrong_credentials_give_a_clear_error(credentials: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid_client"})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(SentinelError, match="COPERNICUS_CLIENT_ID"),
    ):
        sentinel.fetch_band_means(
            FIELD, dt.date(2026, 5, 1), dt.date(2026, 5, 2), client
        )


def test_an_unexpected_response_raises_sentinel_error(credentials: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 600})
        return httpx.Response(200, json={"data": [{"interval": {}}]})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(SentinelError, match="Unexpected"),
    ):
        sentinel.fetch_band_means(
            FIELD, dt.date(2026, 5, 1), dt.date(2026, 5, 2), client
        )


def test_ndvi_image_size_clamps_and_keeps_mercator_aspect() -> None:
    width, height = sentinel.ndvi_image_size(FIELD)
    assert (
        sentinel.NDVI_MIN_LONG_SIDE_PX
        <= max(width, height)
        <= sentinel.NDVI_MAX_LONG_SIDE_PX
    )

    merc_min_x, merc_min_y, merc_max_x, merc_max_y = sentinel.to_mercator(FIELD).bounds
    expected_ratio = (merc_max_x - merc_min_x) / (merc_max_y - merc_min_y)
    assert width / height == pytest.approx(expected_ratio, rel=0.02)

    tiny = Polygon(
        [
            (12.5550, 55.6350),
            (12.5553, 55.6350),
            (12.5553, 55.6352),
            (12.5550, 55.6352),
            (12.5550, 55.6350),
        ]
    )
    tw, th = sentinel.ndvi_image_size(tiny)
    assert max(tw, th) == sentinel.NDVI_MIN_LONG_SIDE_PX

    huge = Polygon(
        [
            (12.40, 55.50),
            (12.60, 55.50),
            (12.60, 55.70),
            (12.40, 55.70),
            (12.40, 55.50),
        ]
    )
    hw, hh = sentinel.ndvi_image_size(huge)
    assert max(hw, hh) == sentinel.NDVI_MAX_LONG_SIDE_PX


def test_ndvi_process_request_uses_epsg_3857_and_single_day() -> None:
    body, width, height = sentinel.ndvi_process_request(FIELD, dt.date(2026, 5, 4))

    bounds = body["input"]["bounds"]
    assert bounds["properties"]["crs"] == sentinel.MERCATOR_CRS_URL
    assert "bbox" not in bounds
    assert bounds["geometry"]["type"] == "Polygon"
    data_inputs = {d["id"]: d for d in body["input"]["data"]}
    assert set(data_inputs) == {"bands", "mask"}
    assert data_inputs["bands"]["dataFilter"]["timeRange"] == {
        "from": "2026-05-04T00:00:00Z",
        "to": "2026-05-05T00:00:00Z",
    }
    assert data_inputs["bands"]["processing"]["upsampling"] == "BILINEAR"
    assert data_inputs["mask"]["processing"]["upsampling"] == "NEAREST"
    assert body["output"]["width"] == width
    assert body["output"]["height"] == height
    assert "colorBlend(ndvi, STOPS, COLORS)" in body["evalscript"]


def test_fetch_ndvi_png_returns_png_and_retries_401(credentials: None) -> None:
    fake_png = sentinel.PNG_MAGIC + b"\x00\x00\x00\rIHDRfake"
    tokens = iter(["old", "new"])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(
                200, json={"access_token": next(tokens), "expires_in": 600}
            )
        if request.headers["Authorization"] == "Bearer old":
            return httpx.Response(401, text="Expired")
        return httpx.Response(200, content=fake_png)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        png, width, height = sentinel.fetch_ndvi_png(FIELD, dt.date(2026, 5, 4), client)

    assert png == fake_png
    assert width > 0 and height > 0


def test_fetch_ndvi_png_rejects_non_png_body(credentials: None) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 600})
        return httpx.Response(200, json={"error": "not a png"})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(SentinelError, match="PNG"),
    ):
        sentinel.fetch_ndvi_png(FIELD, dt.date(2026, 5, 4), client)
