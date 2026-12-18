"""API tests for GET /fields/{id}/satellite. They need the Postgres database.

The download is replaced by a fake that returns band means, so no request
leaves the test.
"""

import datetime as dt
from collections.abc import Callable

import pytest
from conftest import SignUp
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from api.db.models.app_setting import AppSetting
from api.db.models.field import Field
from api.db.models.satellite_observation import SatelliteObservation
from api.satellite import sentinel, store
from api.satellite.sentinel import BandMeans, SentinelError

DEMO_DATE = dt.date(2026, 6, 1)
SOWING_DATE = dt.date(2025, 10, 1)
NEW_FIELD = {
    "name": "Satellite field",
    "geometry": {
        "type": "Polygon",
        "coordinates": [
            [
                [10.38, 55.40],
                [10.40, 55.40],
                [10.40, 55.41],
                [10.38, 55.41],
                [10.38, 55.40],
            ]
        ],
    },
    "sowing_date": SOWING_DATE.isoformat(),
}


def clear(day: dt.date) -> BandMeans:
    return BandMeans(day, 1.0, b04=0.05, b05=0.10, b08=0.40, b8a=0.40, b11=0.20)


def cloudy(day: dt.date) -> BandMeans:
    return BandMeans(day, 0.2, b04=0.30, b05=0.30, b08=0.35, b8a=0.35, b11=0.30)


class FakeDownload:
    """Stands in for sentinel.fetch_band_means and records what it was asked.

    fail_from: every range that starts on or after this day fails.
    """

    def __init__(self, days: list[BandMeans]) -> None:
        self.days = days
        self.calls: list[tuple[dt.date, dt.date]] = []
        self.fail_from: dt.date | None = None
        # Runs during the first download, as another request or the seed would
        self.meanwhile: Callable[[], None] | None = None

    def __call__(self, polygon, start, end, client=None) -> list[BandMeans]:
        self.calls.append((start, end))
        if self.meanwhile is not None:
            self.meanwhile()
            self.meanwhile = None
        if self.fail_from is not None and start >= self.fail_from:
            raise SentinelError("Statistical API answered 429")
        return [d for d in self.days if start <= d.date <= end]

    def asked(self) -> tuple[dt.date, dt.date]:
        """The first and last day asked for. The ranges follow each other."""
        for (_, end), (start, _) in zip(self.calls, self.calls[1:], strict=False):
            assert start == end + dt.timedelta(days=1)
        return self.calls[0][0], self.calls[-1][1]


@pytest.fixture(autouse=True)
def no_dmi(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routers.fields.wind_station_or_none", lambda _: None)


@pytest.fixture(autouse=True)
def demo_date(db: Session) -> None:
    db.get(AppSetting, 1).demo_date = DEMO_DATE
    db.flush()


@pytest.fixture
def download(monkeypatch: pytest.MonkeyPatch) -> FakeDownload:
    fake = FakeDownload(
        [
            clear(dt.date(2026, 3, 10)),
            cloudy(dt.date(2026, 3, 12)),
            clear(dt.date(2026, 4, 20)),
            clear(dt.date(2026, 6, 15)),  # after the demo date
        ]
    )
    monkeypatch.setattr(sentinel, "ENABLED", True)
    monkeypatch.setattr(sentinel, "fetch_band_means", fake)
    # No wait after a failure, unless a test sets one
    monkeypatch.setattr(store, "RETRY_AFTER_FAILURE_SECONDS", 0)
    monkeypatch.setattr(store, "_retry_at", {})
    monkeypatch.setattr(store, "_downloading", set())
    return fake


def checked(db: Session, field_id: int) -> tuple[dt.date | None, dt.date | None]:
    field = db.get(Field, field_id)
    db.refresh(field)
    return field.satellite_checked_from, field.satellite_checked_until


@pytest.fixture
def owner(sign_up: SignUp) -> dict[str, str]:
    _, headers = sign_up()
    return headers


@pytest.fixture
def field_id(client: TestClient, owner: dict[str, str]) -> int:
    response = client.post("/fields", json=NEW_FIELD, headers=owner)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def satellite(client: TestClient, field_id: int, headers: dict[str, str]) -> dict:
    response = client.get(f"/fields/{field_id}/satellite", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_returns_the_clear_dates_up_to_the_demo_date(
    client: TestClient, field_id: int, owner: dict[str, str], download: FakeDownload
) -> None:
    body = satellite(client, field_id, owner)

    assert download.asked() == (SOWING_DATE, DEMO_DATE)
    assert body["complete"] is True
    assert body["check"] is None
    assert [o["date"] for o in body["observations"]] == ["2026-03-10", "2026-04-20"]
    first = body["observations"][0]
    assert first["ndvi"] == pytest.approx(0.35 / 0.45)
    assert first["ndre"] == pytest.approx(0.6)
    assert first["reci"] == pytest.approx(3.0)
    assert first["ndwi"] == pytest.approx(0.2 / 0.6)


def test_a_cloudy_date_is_stored_but_not_shown(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    body = satellite(client, field_id, owner)

    row = db.get(SatelliteObservation, (field_id, dt.date(2026, 3, 12)))
    assert row is not None
    assert row.clear_fraction == 0.2
    assert row.b08 == 0.35
    # The route decides from clear_fraction, so the indices are stored
    assert row.ndvi is not None
    assert "2026-03-12" not in [o["date"] for o in body["observations"]]
    assert checked(db, field_id) == (SOWING_DATE, DEMO_DATE)


def test_updated_at_counts_a_check_that_found_only_clouds(
    client: TestClient, field_id: int, owner: dict[str, str], download: FakeDownload
) -> None:
    download.days = [cloudy(dt.date(2026, 3, 12))]

    body = satellite(client, field_id, owner)

    assert body["observations"] == []
    assert body["updated_at"] is not None


def test_updated_at_is_null_before_the_first_download(
    client: TestClient, field_id: int, owner: dict[str, str], download: FakeDownload
) -> None:
    download.days = []

    assert satellite(client, field_id, owner)["updated_at"] is None


def test_a_day_is_never_asked_for_twice(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    satellite(client, field_id, owner)
    first_calls = len(download.calls)
    satellite(client, field_id, owner)
    assert len(download.calls) == first_calls

    # The demo date moves on: only the new days are asked for
    db.get(AppSetting, 1).demo_date = dt.date(2026, 6, 20)
    db.flush()
    body = satellite(client, field_id, owner)

    assert download.calls[first_calls:] == [(dt.date(2026, 6, 2), dt.date(2026, 6, 20))]
    assert body["observations"][-1]["date"] == "2026-06-15"


def test_moving_the_demo_date_back_hides_later_dates(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    satellite(client, field_id, owner)
    first_calls = len(download.calls)
    db.get(AppSetting, 1).demo_date = dt.date(2026, 4, 1)
    db.flush()

    body = satellite(client, field_id, owner)

    assert len(download.calls) == first_calls
    assert [o["date"] for o in body["observations"]] == ["2026-03-10"]


def test_a_failed_download_shows_the_stored_dates_and_tries_again(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    download.fail_from = SOWING_DATE

    body = satellite(client, field_id, owner)

    assert body["observations"] == []
    assert body["complete"] is False
    assert checked(db, field_id) == (None, None)
    download.fail_from = None
    body = satellite(client, field_id, owner)
    assert len(body["observations"]) == 2
    assert body["complete"] is True
    assert download.calls[-1][1] == DEMO_DATE


def test_the_ranges_before_a_failed_one_are_kept(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    # The ranges before March work, the one from March fails
    download.fail_from = dt.date(2026, 3, 1)

    body = satellite(client, field_id, owner)

    stored_until = download.calls[-2][1]  # the end of the last range that worked
    assert checked(db, field_id) == (SOWING_DATE, stored_until)
    assert [o["date"] for o in body["observations"]] == ["2026-03-10"]
    # The next call starts after the stored ranges, not at the sowing again
    calls_before = len(download.calls)
    download.fail_from = None
    body = satellite(client, field_id, owner)
    assert download.calls[calls_before][0] == stored_until + dt.timedelta(days=1)
    assert len(body["observations"]) == 2


def test_without_credentials_nothing_is_downloaded(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sentinel, "ENABLED", False)

    body = satellite(client, field_id, owner)

    assert body["observations"] == []
    assert body["complete"] is False
    assert download.calls == []


def test_days_too_recent_for_the_archive_are_not_asked_for(
    db: Session, field_id: int, download: FakeDownload
) -> None:
    field = db.get(Field, field_id)

    store.update_observations(db, field, DEMO_DATE, today=dt.date(2026, 5, 20))

    assert download.asked() == (SOWING_DATE, dt.date(2026, 5, 18))
    assert checked(db, field_id) == (SOWING_DATE, dt.date(2026, 5, 18))


def test_a_failed_download_waits_before_the_next_try(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(store, "RETRY_AFTER_FAILURE_SECONDS", 600)
    download.fail_from = SOWING_DATE
    satellite(client, field_id, owner)

    download.fail_from = None
    body = satellite(client, field_id, owner)

    assert len(download.calls) == 1
    assert body["observations"] == []


def test_a_field_that_downloads_is_not_downloaded_again_at_the_same_time(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    # Another request of this process is downloading the field
    store._downloading.add(field_id)

    body = satellite(client, field_id, owner)

    assert download.calls == []
    assert body["observations"] == []
    # The page can tell that more dates are coming
    assert body["complete"] is False


def test_an_earlier_sowing_date_asks_only_for_the_new_days(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    satellite(client, field_id, owner)
    first_calls = len(download.calls)

    response = client.patch(
        f"/fields/{field_id}", json={"sowing_date": "2025-09-01"}, headers=owner
    )
    assert response.status_code == 200, response.text
    satellite(client, field_id, owner)

    assert download.calls[first_calls:] == [(dt.date(2025, 9, 1), dt.date(2025, 9, 30))]
    assert checked(db, field_id) == (dt.date(2025, 9, 1), DEMO_DATE)


def test_a_later_sowing_date_hides_the_dates_before_it(
    client: TestClient, field_id: int, owner: dict[str, str], download: FakeDownload
) -> None:
    satellite(client, field_id, owner)
    first_calls = len(download.calls)

    response = client.patch(
        f"/fields/{field_id}", json={"sowing_date": "2026-04-01"}, headers=owner
    )
    assert response.status_code == 200, response.text
    body = satellite(client, field_id, owner)

    assert len(download.calls) == first_calls
    assert [o["date"] for o in body["observations"]] == ["2026-04-20"]


def test_a_new_season_starts_a_new_checked_range(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    satellite(client, field_id, owner)
    db.get(AppSetting, 1).demo_date = dt.date(2027, 3, 1)
    db.flush()

    response = client.patch(
        f"/fields/{field_id}", json={"sowing_date": "2026-10-01"}, headers=owner
    )
    assert response.status_code == 200, response.text
    store.update_observations(
        db, db.get(Field, field_id), dt.date(2027, 3, 1), today=dt.date(2027, 3, 10)
    )

    assert download.calls[-1] == (dt.date(2026, 12, 30), dt.date(2027, 3, 1))
    assert checked(db, field_id) == (dt.date(2026, 10, 1), dt.date(2027, 3, 1))


def test_deleting_the_field_deletes_its_observations(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    satellite(client, field_id, owner)

    response = client.delete(f"/fields/{field_id}", headers=owner)

    assert response.status_code == 204
    rows = db.scalars(
        select(SatelliteObservation).where(SatelliteObservation.field_id == field_id)
    )
    assert rows.all() == []


def test_a_user_who_is_not_a_member_gets_404(
    client: TestClient, field_id: int, sign_up: SignUp, download: FakeDownload
) -> None:
    _, stranger = sign_up()

    response = client.get(f"/fields/{field_id}/satellite", headers=stranger)

    assert response.status_code == 404
    assert download.calls == []


def test_a_new_outline_during_the_download_stores_nothing(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    def new_outline() -> None:
        # What the demo seed does when it moves a field (api.db.seed)
        db.execute(
            update(Field)
            .where(Field.id == field_id)
            .values(geom=func.ST_Translate(Field.geom, 0.001, 0))
        )
        db.commit()

    download.meanwhile = new_outline
    body = satellite(client, field_id, owner)

    assert body["observations"] == []
    assert checked(db, field_id) == (None, None)
    assert len(download.calls) == 1
    # The next call downloads the new outline from the sowing
    satellite(client, field_id, owner)
    assert download.calls[1][0] == SOWING_DATE


def test_a_range_moved_on_by_another_request_is_not_overwritten(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    def other_request() -> None:
        db.execute(
            update(Field)
            .where(Field.id == field_id)
            .values(
                satellite_checked_from=SOWING_DATE,
                satellite_checked_until=DEMO_DATE,
            )
        )
        db.commit()

    download.meanwhile = other_request
    satellite(client, field_id, owner)

    assert checked(db, field_id) == (SOWING_DATE, DEMO_DATE)
    assert len(download.calls) == 1


def test_a_field_deleted_during_the_download_gives_no_server_error(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    def delete_field() -> None:
        # Another request deletes the field while Copernicus answers
        db.execute(delete(Field).where(Field.id == field_id))
        db.commit()

    download.meanwhile = delete_field
    body = satellite(client, field_id, owner)

    assert body["observations"] == []
    assert body["complete"] is False
    assert len(download.calls) == 1


FAKE_PNG = sentinel.PNG_MAGIC + b"\x00\x00\x00\rIHDRndvi"


@pytest.fixture
def reset_map_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(store, "_inflight_maps", {})
    monkeypatch.setattr(store, "_map_retry_at", {})


def test_satellite_series_includes_map_availability_and_ramp(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
) -> None:
    body = satellite(client, field_id, owner)

    assert body["ndvi_map_available"] is True
    assert len(body["ndvi_ramp"]) == len(sentinel.NDVI_RAMP)
    assert body["ndvi_ramp"][0]["color"] == sentinel.NDVI_RAMP[0][1]


def test_ndvi_map_downloads_caches_and_supports_etag(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    satellite(client, field_id, owner)
    calls: list[dt.date] = []

    def fake_fetch(polygon, day, client=None):
        calls.append(day)
        return FAKE_PNG, 200, 140

    monkeypatch.setattr(sentinel, "fetch_ndvi_png", fake_fetch)

    first = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert first.status_code == 200
    assert first.headers["content-type"] == "image/png"
    assert first.content == FAKE_PNG
    assert "ETag" in first.headers
    assert len(calls) == 1

    # Cached in Postgres: second request does not call Copernicus
    second = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert second.status_code == 200
    assert second.content == FAKE_PNG
    assert len(calls) == 1

    # Conditional request with matching ETag returns 304
    not_modified = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20",
        headers={**owner, "If-None-Match": first.headers["ETag"]},
    )
    assert not_modified.status_code == 304


def test_ndvi_map_invalidates_cache_when_outline_changes(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from geoalchemy2.shape import from_shape
    from shapely.geometry import Polygon

    satellite(client, field_id, owner)
    calls: list[dt.date] = []

    def fake_fetch(polygon, day, client=None):
        calls.append(day)
        return FAKE_PNG + str(len(calls)).encode(), 200, 140

    monkeypatch.setattr(sentinel, "fetch_ndvi_png", fake_fetch)

    first = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert first.status_code == 200
    assert len(calls) == 1

    # Change field outline
    shifted = Polygon(
        [
            (10.381, 55.40),
            (10.401, 55.40),
            (10.401, 55.41),
            (10.381, 55.41),
            (10.381, 55.40),
        ]
    )
    db.execute(
        update(Field)
        .where(Field.id == field_id)
        .values(geom=from_shape(shifted, srid=4326))
    )
    db.commit()

    second = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert second.status_code == 200
    assert len(calls) == 2
    assert second.headers["ETag"] != first.headers["ETag"]


def test_ndvi_map_rejects_cloudy_future_missing_and_non_member(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    sign_up: SignUp,
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    satellite(client, field_id, owner)
    monkeypatch.setattr(
        sentinel,
        "fetch_ndvi_png",
        lambda polygon, day, client=None: (FAKE_PNG, 200, 140),
    )

    # Cloudy date -> 404
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-03-12", headers=owner
        ).status_code
        == 404
    )
    # Date after demo_date -> 404
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-06-15", headers=owner
        ).status_code
        == 404
    )
    # Missing date -> 404
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-01", headers=owner
        ).status_code
        == 404
    )
    # Non-member -> 404
    _, stranger = sign_up()
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=stranger
        ).status_code
        == 404
    )


def test_ndvi_map_returns_503_when_disabled_and_502_on_copernicus_error(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    satellite(client, field_id, owner)

    monkeypatch.setattr(sentinel, "ENABLED", False)
    disabled = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert disabled.status_code == 503

    monkeypatch.setattr(sentinel, "ENABLED", True)

    def fail(polygon, day, client=None):
        raise SentinelError("Process API answered 429")

    monkeypatch.setattr(sentinel, "fetch_ndvi_png", fail)
    failed = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert failed.status_code == 502


def test_ndvi_map_viewer_member_gets_200_and_weak_etag_304(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    sign_up: SignUp,
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.db.models.field_member import FieldMember, FieldRole
    from api.db.models.user import User

    satellite(client, field_id, owner)
    viewer_email, viewer_headers = sign_up()
    viewer_user = db.scalar(select(User).where(User.email == viewer_email))
    db.add(
        FieldMember(field_id=field_id, user_id=viewer_user.id, role=FieldRole.viewer)
    )
    db.commit()

    monkeypatch.setattr(
        sentinel,
        "fetch_ndvi_png",
        lambda polygon, day, client=None: (FAKE_PNG, 200, 140),
    )
    res = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=viewer_headers
    )
    assert res.status_code == 200
    assert res.headers["cache-control"] == "private, no-cache"

    weak = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20",
        headers={
            **viewer_headers,
            "If-None-Match": f'"other", W/{res.headers["ETag"]}',
        },
    )
    assert weak.status_code == 304


def test_ndvi_map_rejects_before_season_start_and_bad_date(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
) -> None:
    satellite(client, field_id, owner)
    # Move sowing date after 2026-03-10 so that observation is before season_start
    db.execute(
        update(Field)
        .where(Field.id == field_id)
        .values(sowing_date=dt.date(2026, 4, 1))
    )
    db.commit()

    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-03-10", headers=owner
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=not-a-date", headers=owner
        ).status_code
        == 422
    )


def test_ndvi_map_backoff_skips_second_copernicus_call_and_isolates_dates(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    satellite(client, field_id, owner)
    monkeypatch.setattr(store, "RETRY_AFTER_FAILURE_SECONDS", 600)
    calls: list[dt.date] = []

    def flaky(polygon, day, client=None):
        calls.append(day)
        if day == dt.date(2026, 4, 20):
            raise SentinelError("Process API 500")
        return FAKE_PNG, 200, 140

    monkeypatch.setattr(sentinel, "fetch_ndvi_png", flaky)

    # First failure records per-date backoff
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
        ).status_code
        == 502
    )
    assert len(calls) == 1

    # Second call for same date returns 502 without calling Copernicus
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
        ).status_code
        == 502
    )
    assert len(calls) == 1

    # A different clear date is not blocked by the failed date
    assert (
        client.get(
            f"/fields/{field_id}/satellite/ndvi-map?date=2026-03-10", headers=owner
        ).status_code
        == 200
    )
    assert len(calls) == 2


def test_ndvi_map_deleted_field_mid_download_returns_404_without_backoff(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    satellite(client, field_id, owner)
    monkeypatch.setattr(store, "RETRY_AFTER_FAILURE_SECONDS", 600)

    def delete_during_fetch(polygon, day, client=None):
        db.execute(delete(Field).where(Field.id == field_id))
        db.commit()
        return FAKE_PNG, 200, 140

    monkeypatch.setattr(sentinel, "fetch_ndvi_png", delete_during_fetch)

    res = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert res.status_code == 404
    assert (field_id, dt.date(2026, 4, 20)) not in store._map_retry_at


class InsertOnWait:
    """Stands in for the threading.Event of a download that another request runs.

    wait() is where the other request would finish, so it stores that
    request's PNG (or nothing, when it failed) before it returns.
    """

    def __init__(self, store_row: Callable[[], None] | None) -> None:
        self.store_row = store_row
        self.waits = 0

    def wait(self, timeout: float | None = None) -> bool:
        self.waits += 1
        if self.store_row is not None:
            self.store_row()
        return True


def test_ndvi_map_waiter_reuses_concurrent_download(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from geoalchemy2.shape import to_shape

    from api.db.models.satellite_ndvi_map import SatelliteNdviMap

    satellite(client, field_id, owner)
    day = dt.date(2026, 4, 20)
    field = db.get(Field, field_id)
    expected_hash = store.outline_hash(to_shape(field.geom))

    def other_request_stores_png() -> None:
        db.add(
            SatelliteNdviMap(
                field_id=field_id,
                date=day,
                outline_hash=expected_hash,
                png=FAKE_PNG,
                width=200,
                height=140,
            )
        )
        db.commit()

    # No row is stored yet, so the request finds the download in flight and
    # waits for it instead of calling Copernicus itself
    waiting = InsertOnWait(other_request_stores_png)
    store._inflight_maps[(field_id, day)] = waiting
    calls: list[dt.date] = []
    monkeypatch.setattr(
        sentinel,
        "fetch_ndvi_png",
        lambda polygon, d, client=None: (calls.append(d) or FAKE_PNG, 200, 140),
    )

    res = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert res.status_code == 200
    assert res.content == FAKE_PNG
    assert waiting.waits == 1
    assert calls == []


def test_ndvi_map_waiter_gives_502_when_the_other_download_fails(
    client: TestClient,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    satellite(client, field_id, owner)
    waiting = InsertOnWait(None)
    store._inflight_maps[(field_id, dt.date(2026, 4, 20))] = waiting
    calls: list[dt.date] = []
    monkeypatch.setattr(
        sentinel,
        "fetch_ndvi_png",
        lambda polygon, d, client=None: (calls.append(d) or FAKE_PNG, 200, 140),
    )

    res = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert res.status_code == 502
    assert waiting.waits == 1
    assert calls == []


def test_ndvi_map_field_deleted_after_the_save_returns_404(
    client: TestClient,
    db: Session,
    field_id: int,
    owner: dict[str, str],
    download: FakeDownload,
    reset_map_state: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    satellite(client, field_id, owner)
    downloaded = False

    def fetch(polygon, day, client=None):
        nonlocal downloaded
        downloaded = True
        return FAKE_PNG, 200, 140

    monkeypatch.setattr(sentinel, "fetch_ndvi_png", fetch)

    # Another request deletes the field right after the PNG is saved
    real_commit = db.commit

    def commit_then_delete() -> None:
        nonlocal downloaded
        real_commit()
        if downloaded:
            downloaded = False
            db.execute(delete(Field).where(Field.id == field_id))
            real_commit()

    monkeypatch.setattr(db, "commit", commit_then_delete)

    res = client.get(
        f"/fields/{field_id}/satellite/ndvi-map?date=2026-04-20", headers=owner
    )
    assert res.status_code == 404
    assert (field_id, dt.date(2026, 4, 20)) not in store._map_retry_at
