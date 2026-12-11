"""A small in-process sliding-window rate limiter.

Used to slow down password guessing and mass registration per client address.
It is per process: behind several API workers each keeps its own counts, so the
effective limit is multiplied by the worker count. Account lockout (in the
database) is the second, process-independent line of defence.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from app.core.errors import RateLimitedError


class SlidingWindowLimiter:
    def __init__(
        self,
        *,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = 10_000,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> None:
        """Record one attempt for ``key``; raise RateLimitedError when over the limit."""
        now = self._clock()
        with self._lock:
            if len(self._hits) >= self._max_keys and key not in self._hits:
                self._evict(now)
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                raise RateLimitedError("Too many attempts. Wait a minute and try again.")
            hits.append(now)

    def _evict(self, now: float) -> None:
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self._window]:
            del self._hits[key]
        if len(self._hits) >= self._max_keys:  # still full: drop the oldest key
            oldest = min(self._hits, key=lambda k: self._hits[k][-1])
            del self._hits[oldest]
