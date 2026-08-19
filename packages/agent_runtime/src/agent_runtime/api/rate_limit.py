"""In-process rate limiter for Control API (single-node)."""

from __future__ import annotations

import time
import threading
from collections import defaultdict, deque
from dataclasses import dataclass


@dataclass
class RateLimitConfig:
    requests_per_window: int = 120
    window_seconds: float = 60.0
    enabled: bool = True


class RateLimiter:
    def __init__(self, config: RateLimitConfig | None = None):
        self.config = config or RateLimitConfig()
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        if not self.config.enabled:
            return True
        now = time.monotonic()
        window = self.config.window_seconds
        limit = self.config.requests_per_window
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True
