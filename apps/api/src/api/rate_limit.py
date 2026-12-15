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
from collections import OrderedDict, deque
from collections.abc import Callable

from fastapi import HTTPException, status

# The most keys a limiter keeps, so a stream of random emails or addresses
# cannot fill the memory. Past it, the keys used longest ago are dropped.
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
        # Least recently used key first, so the oldest can be dropped
        self._events: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> int | None:
        """Seconds until the key may try again, or None when it may try now."""
        with self._lock:
            return self._wait(self._events.get(key), self._clock())

    def acquire(self, key: str) -> int | None:
        """Count one event for the key if it is under the limit.

        Returns None when the event was counted, else the seconds to wait. The
        check and the count happen under one lock, so requests that arrive at
        the same moment cannot all pass a check made before any of them counted.
        """
        with self._lock:
            now = self._clock()
            events = self._events.get(key)
            wait = self._wait(events, now)
            if wait is not None:
                return wait
            if events is None:
                self._make_room(now)
                events = self._events[key] = deque()
            self._events.move_to_end(key)
            events.append(now)
            return None

    def release(self, key: str) -> None:
        """Give back the key's newest event, for a try that did not fail.

        A route that counts failures only counts every try first, so requests
        at the same moment cannot pass the limit, and gives the count back once
        the try worked. Other events of the key stay counted.
        """
        with self._lock:
            events = self._events.get(key)
            if events:
                events.pop()

    def forget(self, key: str) -> None:
        """Drop the key's events, for example after a successful login."""
        with self._lock:
            self._events.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()

    def _wait(self, events: deque[float] | None, now: float) -> int | None:
        """The seconds until the events fall under the limit, or None."""
        if events is None:
            return None
        while events and events[0] <= now - self.window_seconds:
            events.popleft()
        if len(events) < self.limit:
            return None
        # The count falls under the limit when this event leaves the window
        leaves_last = events[len(events) - self.limit]
        return max(1, math.ceil(leaves_last + self.window_seconds - now))

    def _make_room(self, now: float) -> None:
        """Keep the number of keys under MAX_KEYS before a new key is added.

        First drop the keys that are quiet, then the keys used longest ago.
        Room is made for a tenth of MAX_KEYS at once, so the full scan runs at
        most once per that many new keys, not on every request.
        """
        if len(self._events) < MAX_KEYS:
            return
        cutoff = now - self.window_seconds
        for key in list(self._events):
            if not self._events[key] or self._events[key][-1] <= cutoff:
                del self._events[key]
        target = MAX_KEYS - max(1, MAX_KEYS // 10)
        while len(self._events) > target:
            self._events.popitem(last=False)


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
