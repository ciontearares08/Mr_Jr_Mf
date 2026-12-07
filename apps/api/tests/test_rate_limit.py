"""Tests for the in-memory rate limiter. No database needed."""

import pytest
from fastapi import HTTPException

from api import rate_limit
from api.rate_limit import RateLimiter, check


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_the_limit_allows_up_to_limit_events_then_says_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(limit=3, window_seconds=60, clock=clock)

    for _ in range(3):
        assert limiter.retry_after("a") is None
        limiter.hit("a")

    assert limiter.retry_after("a") == 60


def test_an_event_leaves_the_window_after_window_seconds() -> None:
    clock = Clock()
    limiter = RateLimiter(limit=2, window_seconds=60, clock=clock)
    limiter.hit("a")
    clock.now += 30
    limiter.hit("a")

    clock.now += 29  # the first event is 59 s old
    assert limiter.retry_after("a") == 1
    clock.now += 1  # now 60 s old: out of the window
    assert limiter.retry_after("a") is None


def test_keys_are_counted_apart() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=Clock())
    limiter.hit("a")

    assert limiter.retry_after("a") is not None
    assert limiter.retry_after("b") is None


def test_forget_clears_one_key() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=Clock())
    limiter.hit("a")
    limiter.hit("b")

    limiter.forget("a")

    assert limiter.retry_after("a") is None
    assert limiter.retry_after("b") is not None


def test_quiet_keys_are_dropped_when_there_are_too_many(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 3)
    clock = Clock()
    limiter = RateLimiter(limit=5, window_seconds=60, clock=clock)
    for key in ("a", "b", "c"):
        limiter.hit(key)
    clock.now += 61  # all three are quiet now

    limiter.hit("d")

    assert set(limiter._events) == {"d"}


def test_check_raises_429_with_the_longest_wait() -> None:
    check(None, None)  # nothing to wait for: no error

    with pytest.raises(HTTPException) as error:
        check(None, 30, 120)

    assert error.value.status_code == 429
    assert error.value.headers == {"Retry-After": "120"}
    assert error.value.detail == "Too many attempts. Try again in 2 minutes."
