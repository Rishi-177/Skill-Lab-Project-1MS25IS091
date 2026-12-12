"""Per-IP sliding-window rate limiter resilient to X-Forwarded-For spoofing."""

from __future__ import annotations

import ipaddress
import threading
import time
from collections import deque
from typing import Callable, Optional

from fastapi import Request


def get_client_ip(request: Request, trust_proxy_hops: int) -> str:
    """Determine client IP without trusting spoofed leftmost X-Forwarded-For entries.

    Behind a reverse proxy like Render, the edge appends the true connecting IP
    to the right end of X-Forwarded-For. Counting `trust_proxy_hops` from the right
    selects the IP added by the outermost trusted proxy rather than an attacker-
    injected leftmost header value. When `trust_proxy_hops <= 0`, headers are ignored
    and the direct TCP peer (`request.client.host`) is returned.
    """
    direct_host = request.client.host if request.client and request.client.host else "unknown"
    if trust_proxy_hops <= 0:
        return direct_host

    xff = request.headers.get("x-forwarded-for", "")
    if not xff:
        return direct_host

    candidates = [part.strip() for part in xff.split(",") if part.strip()]
    if len(candidates) < trust_proxy_hops:
        return direct_host

    selected = candidates[-trust_proxy_hops]
    try:
        ipaddress.ip_address(selected)
        return selected
    except ValueError:
        return direct_host


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding window rate limiter keyed by client IP."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: int = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._calls_since_prune = 0

    def check(self, key: str) -> tuple[bool, Optional[int]]:
        """Check and record a request for `key`. Returns (allowed, retry_after_seconds)."""
        now = self._clock()
        cutoff = now - self.window_seconds

        with self._lock:
            self._calls_since_prune += 1
            if self._calls_since_prune >= 256:
                self._prune_locked(cutoff)
                self._calls_since_prune = 0

            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return False, retry_after

            bucket.append(now)
            return True, None

    def _prune_locked(self, cutoff: float) -> None:
        stale_keys = [
            k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff
        ]
        for k in stale_keys:
            del self._buckets[k]
