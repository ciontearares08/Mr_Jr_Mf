"""Tests for the in-memory rate limiter. No database needed."""

import threading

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
        assert limiter.acquire("a") is None

    assert limiter.retry_after("a") == 60
    assert limiter.acquire("a") == 60


def test_a_refused_event_is_not_counted() -> None:
    clock = Clock()
    limiter = RateLimiter(limit=1, window_seconds=60, clock=clock)
    limiter.acquire("a")
    clock.now += 30
    assert limiter.acquire("a") == 30  # refused, so it does not extend the wait

    clock.now += 30
    assert limiter.acquire("a") is None


def test_an_event_leaves_the_window_after_window_seconds() -> None:
    clock = Clock()
    limiter = RateLimiter(limit=2, window_seconds=60, clock=clock)
    limiter.acquire("a")
    clock.now += 30
    limiter.acquire("a")

    clock.now += 29  # the first event is 59 s old
    assert limiter.retry_after("a") == 1
    clock.now += 1  # now 60 s old: out of the window
    assert limiter.retry_after("a") is None


def test_parallel_callers_cannot_pass_the_limit_together() -> None:
    limiter = RateLimiter(limit=10, window_seconds=60)
    start = threading.Barrier(50)
    passed: list[bool] = []

    def call() -> None:
        start.wait()
        passed.append(limiter.acquire("a") is None)

    threads = [threading.Thread(target=call) for _ in range(50)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert passed.count(True) == 10


def test_keys_are_counted_apart() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=Clock())
    limiter.acquire("a")

    assert limiter.retry_after("a") is not None
    assert limiter.retry_after("b") is None


def test_reading_a_key_does_not_store_it() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=Clock())

    limiter.retry_after("a")

    assert "a" not in limiter._events


def test_forget_clears_one_key() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=Clock())
    limiter.acquire("a")
    limiter.acquire("b")

    limiter.forget("a")

    assert limiter.retry_after("a") is None
    assert limiter.retry_after("b") is not None


def test_release_gives_back_one_event() -> None:
    limiter = RateLimiter(limit=2, window_seconds=60, clock=Clock())
    limiter.acquire("a")
    limiter.acquire("a")

    limiter.release("a")
    limiter.release("b")  # an unknown key is no error

    assert limiter.acquire("a") is None
    assert limiter.acquire("a") == 60


def test_quiet_keys_are_dropped_when_there_are_too_many(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 3)
    clock = Clock()
    limiter = RateLimiter(limit=5, window_seconds=60, clock=clock)
    for key in ("a", "b", "c"):
        limiter.acquire(key)
    clock.now += 61  # all three are quiet now

    limiter.acquire("d")

    assert set(limiter._events) == {"d"}


def test_the_keys_used_longest_ago_go_when_none_are_quiet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rate_limit, "MAX_KEYS", 10)
    limiter = RateLimiter(limit=5, window_seconds=60, clock=Clock())
    for number in range(10):
        limiter.acquire(f"key{number}")
    limiter.acquire("key0")  # used again, so now the most recent

    limiter.acquire("new")

    # Room for a tenth of MAX_KEYS: key1, the one used longest ago, goes
    assert len(limiter._events) == 10
    assert "key1" not in limiter._events
    assert {"key0", "new"} <= set(limiter._events)


def test_check_raises_429_with_the_longest_wait() -> None:
    check(None, None)  # nothing to wait for: no error

    with pytest.raises(HTTPException) as error:
        check(None, 30, 120)

    assert error.value.status_code == 429
    assert error.value.headers == {"Retry-After": "120"}
    assert error.value.detail == "Too many attempts. Try again in 2 minutes."
