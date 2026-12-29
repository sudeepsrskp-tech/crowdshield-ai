"""Lightweight thread-safe in-memory sliding-window rate limiter for auth endpoints."""

from collections import deque
import threading
import time


class SlidingWindowLimiter:
    """Tracks request timestamps per key over a sliding time window."""

    def __init__(self, max_requests: int, window_seconds: int, max_keys: int = 10_000):
        self.max_requests = max(int(max_requests), 1)
        self.window_seconds = max(int(window_seconds), 1)
        self.max_keys = max(int(max_keys), 100)
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> tuple[bool, int]:
        """Record a hit for `key`. Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if key not in self._hits and len(self._hits) >= self.max_keys:
                stale = [k for k, dq in self._hits.items() if not dq or dq[-1] <= cutoff]
                for k in stale:
                    del self._hits[k]
                while len(self._hits) >= self.max_keys:
                    oldest_key = next(iter(self._hits))
                    del self._hits[oldest_key]

            bucket = self._hits.get(key)
            if bucket is None:
                bucket = deque()
                self._hits[key] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)
