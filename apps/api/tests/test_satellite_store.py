"""Tests of the checked range in api.satellite.store, without the database."""

import datetime as dt

import pytest

from api.satellite import sentinel, store

D = dt.date


@pytest.fixture(autouse=True)
def short_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    # 10 days per request keeps the expected lists short
    date_ranges = sentinel.date_ranges
    monkeypatch.setattr(
        sentinel, "date_ranges", lambda start, end: date_ranges(start, end, days=10)
    )


def fetch(season, checked):
    return list(store.ranges_to_fetch(season, checked))


def test_nothing_asked_yet_gives_the_whole_season_oldest_first() -> None:
    assert fetch((D(2026, 3, 1), D(2026, 3, 15)), None) == [
        (D(2026, 3, 1), D(2026, 3, 10)),
        (D(2026, 3, 11), D(2026, 3, 15)),
    ]


def test_a_later_demo_date_asks_only_for_the_new_days() -> None:
    checked = (D(2026, 3, 1), D(2026, 3, 15))

    assert fetch((D(2026, 3, 1), D(2026, 3, 20)), checked) == [
        (D(2026, 3, 16), D(2026, 3, 20))
    ]
    assert fetch((D(2026, 3, 1), D(2026, 3, 10)), checked) == []


def test_an_earlier_sowing_asks_for_the_earlier_days_newest_first() -> None:
    checked = (D(2026, 3, 1), D(2026, 3, 15))

    assert fetch((D(2026, 2, 10), D(2026, 3, 15)), checked) == [
        (D(2026, 2, 20), D(2026, 2, 28)),
        (D(2026, 2, 10), D(2026, 2, 19)),
    ]


def test_each_stored_request_keeps_the_range_without_gaps() -> None:
    checked = (D(2026, 3, 1), D(2026, 3, 15))
    season = (D(2026, 2, 10), D(2026, 3, 30))

    for request in fetch(season, checked):
        checked = store.checked_after(checked, request)
        assert checked[0] <= request[0] and request[1] <= checked[1]

    assert checked == season


def test_a_season_that_does_not_touch_the_range_starts_a_new_one() -> None:
    old = (D(2025, 10, 1), D(2026, 6, 1))
    season = (D(2026, 10, 1), D(2026, 10, 15))

    requests = fetch(season, old)
    checked = old
    for request in requests:
        checked = store.checked_after(checked, request)

    assert requests[0] == (D(2026, 10, 1), D(2026, 10, 10))
    assert checked == season


def test_season_days_stop_before_the_archive_delay() -> None:
    class Field:
        sowing_date = None
        sowing_window_start = D(2026, 3, 1)

    assert store.season_days(Field(), D(2026, 6, 1), today=D(2026, 5, 20)) == (
        D(2026, 3, 1),
        D(2026, 5, 18),
    )
    assert store.season_days(Field(), D(2026, 2, 1), today=D(2026, 5, 20)) is None
