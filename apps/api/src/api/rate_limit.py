"""A small in-memory rate limit for the login and sign-up routes.

The app is public on the cloud, so without a limit anyone could try passwords
or create accounts as fast as the API answers. Each limiter counts events per
key (an email or an IP address) in a sliding window.

The counts live in the memory of one API process. On Cloud Run each instance
counts on its own (at most 2, see deploy.sh), and a restart forgets them. That
is enough to slow guessing down for the demo; a shared store (Redis, Cloud
Armor) would be the next step.
"""

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, status

# Forget keys that have been quiet, once this many are counted, so a stream of
# random emails or addresses cannot fill the memory
MAX_KEYS = 10_000


class RateLimiter:
    """At most `limit` events per key in any `window_seconds` long window."""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> int | None:
        """Seconds until the key may try again, or None when it may try now."""
        with self._lock:
            events = self._recent(key, self._clock())
            if len(events) < self.limit:
                return None
            # The oldest event in the window leaves it first
            return max(1, math.ceil(events[0] + self.window_seconds - self._clock()))

    def hit(self, key: str) -> None:
        """Count one event for the key."""
        with self._lock:
            now = self._clock()
            if len(self._events) >= MAX_KEYS:
                self._forget_quiet_keys(now)
            self._recent(key, now).append(now)

    def forget(self, key: str) -> None:
        """Drop the key's events, for example after a successful login."""
        with self._lock:
            self._events.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()

    def _recent(self, key: str, now: float) -> deque[float]:
        """The key's events inside the window, oldest first."""
        events = self._events.setdefault(key, deque())
        while events and events[0] <= now - self.window_seconds:
            events.popleft()
        return events

    def _forget_quiet_keys(self, now: float) -> None:
        for key in list(self._events):
            if not self._recent(key, now):
                del self._events[key]


def too_many(retry_after: int) -> HTTPException:
    minutes = math.ceil(retry_after / 60)
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=f"Too many attempts. Try again in {minutes} "
        f"minute{'s' if minutes != 1 else ''}.",
        headers={"Retry-After": str(retry_after)},
    )


def check(*waits: int | None) -> None:
    """Raise 429 if any limiter said wait, with the longest wait."""
    longest = max((wait for wait in waits if wait is not None), default=None)
    if longest is not None:
        raise too_many(longest)
