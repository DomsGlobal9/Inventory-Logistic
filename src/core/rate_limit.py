"""A small in-memory rate limiter (token bucket per caller).

Kept in this process's memory, so it holds for ONE server process, which is how this
service must run anyway (the Inventory worker runs in every process). Behind several
processes or servers each would count on its own; move the buckets to Redis then.
"""
import time
from typing import Callable, Dict, Tuple

# Above this many callers tracked, idle (full) buckets are dropped.
MAX_TRACKED = 10_000


class RateLimiter:
    """`per_minute` requests a minute per key, allowing a burst of the same size."""

    def __init__(self, per_minute: int, window_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self.capacity = float(max(per_minute, 1))
        self.refill_per_second = self.capacity / window_seconds
        self.clock = clock
        self._buckets: Dict[str, Tuple[float, float]] = {}  # key -> (tokens, last seen)

    def hit(self, key: str) -> float:
        """Take one request for `key`. Returns 0 if allowed, else the seconds to wait."""
        now = self.clock()
        tokens, last = self._buckets.get(key, (self.capacity, now))
        tokens = min(self.capacity, tokens + (now - last) * self.refill_per_second)
        if tokens >= 1:
            self._buckets[key] = (tokens - 1, now)
            if len(self._buckets) > MAX_TRACKED:
                self._prune(now)
            return 0.0
        self._buckets[key] = (tokens, now)
        return (1 - tokens) / self.refill_per_second

    def forget(self, key: str) -> None:
        """Start again for `key`, as if it had never called."""
        self._buckets.pop(key, None)

    def _prune(self, now: float) -> None:
        full = [key for key, (tokens, last) in self._buckets.items()
                if tokens + (now - last) * self.refill_per_second >= self.capacity]
        for key in full:
            del self._buckets[key]

    def reset(self) -> None:
        self._buckets.clear()
