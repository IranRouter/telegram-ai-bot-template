"""Access control, rate limiting, and input sanitization."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable


class AccessGuard:
    """Restricts bot access to an explicit allowlist unless public mode is enabled."""

    def __init__(self, allowed_user_ids: frozenset[int], allow_public: bool = False):
        self._allowed = allowed_user_ids
        self._allow_public = allow_public

    def is_allowed(self, user_id: int) -> bool:
        if self._allow_public:
            return True
        return user_id in self._allowed


class RateLimiter:
    """Thread-safe sliding-window per-user rate limiter with bounded memory."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        max_users: int = 10_000,
    ):
        self._max_requests = max_requests
        self._window = window_seconds
        self._clock = clock
        self._max_users = max_users
        self._lock = threading.Lock()
        self._buckets: dict[int, deque[float]] = {}

    @property
    def tracked_users(self) -> int:
        with self._lock:
            return len(self._buckets)

    def allow(self, user_id: int) -> bool:
        now = self._clock()
        cutoff = now - self._window
        with self._lock:
            self._evict_stale(cutoff)
            bucket = self._buckets.get(user_id)
            if bucket is None:
                if len(self._buckets) >= self._max_users:
                    oldest_user = min(
                        self._buckets,
                        key=lambda uid: self._buckets[uid][-1] if self._buckets[uid] else 0.0,
                    )
                    del self._buckets[oldest_user]
                bucket = deque()
                self._buckets[user_id] = bucket

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self._max_requests:
                return False
            bucket.append(now)
            return True

    def _evict_stale(self, cutoff: float) -> None:
        stale = [uid for uid, q in self._buckets.items() if not q or q[-1] <= cutoff]
        for uid in stale:
            del self._buckets[uid]


def sanitize_user_text(raw: str, max_chars: int) -> str:
    """Strip null bytes, trim outer whitespace, and enforce maximum prompt length."""
    cleaned = raw.replace("\x00", "").strip()
    if not cleaned:
        raise ValueError("Empty message.")
    if len(cleaned) > max_chars:
        raise ValueError(f"Message exceeds {max_chars} characters.")
    return cleaned
