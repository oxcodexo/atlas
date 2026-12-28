"""Per-friend-key request limiting for the external MCP endpoint."""

from __future__ import annotations

import math
import time
from collections.abc import Callable


class TokenBucketLimiter:
    """In-memory token buckets; the study service runs as one process.

    A bucket holds one minute's allowance and refills continuously.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}

    def retry_after(self, key: str, *, per_minute: int) -> int:
        """Spend one token, or return how many seconds until there is one."""
        now = self._clock()
        tokens, seen = self._buckets.get(key, (float(per_minute), now))
        tokens = min(float(per_minute), tokens + (now - seen) * per_minute / 60)
        if tokens >= 1:
            self._buckets[key] = (tokens - 1, now)
            return 0
        self._buckets[key] = (tokens, now)
        return math.ceil((1 - tokens) * 60 / per_minute - 1e-9)
