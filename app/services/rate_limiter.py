import asyncio
import time
from collections import defaultdict, deque


class RateLimitExceeded(Exception):
    def __init__(self, retry_after_seconds: float):
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"Rate limit exceeded, retry after {retry_after_seconds:.0f}s")


class SlidingWindowRateLimiter:
    """Per-user in-memory sliding-window rate limiter.

    Demo-scoped: state lives in process memory, so limits reset on restart
    and are not shared across multiple app instances. In production this
    would be backed by Redis (e.g. INCR + EXPIRE, or a sorted set keyed by
    timestamp) so limits hold across a horizontally scaled deployment.
    """

    def __init__(self, max_events: int, window_seconds: float = 3600.0):
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events: dict[str, deque] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def check_and_consume(self, key: str, count: int = 1) -> tuple[int, float]:
        async with self._lock:
            now = time.monotonic()
            window = self._events[key]
            cutoff = now - self.window_seconds
            while window and window[0] < cutoff:
                window.popleft()

            if len(window) + count > self.max_events:
                retry_after = self.window_seconds - (now - window[0]) if window else self.window_seconds
                raise RateLimitExceeded(max(retry_after, 0.0))

            for _ in range(count):
                window.append(now)

            remaining = self.max_events - len(window)
            return remaining, self.window_seconds
