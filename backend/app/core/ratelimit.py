"""In-memory sliding-window rate limits per client (PLAN.md §7.5 abuse limits).

One process, so memory is enough; several replicas would need Redis instead.
"""

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, window_s: float = 3600.0):
        self.window_s = window_s
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def hit(self, bucket: str, client: str, limit: int) -> float | None:
        """Counts a request. Returns None if allowed, else seconds until the next one is."""
        now = time.monotonic()
        hits = self._hits[(bucket, client)]
        while hits and hits[0] <= now - self.window_s:
            hits.popleft()
        if len(hits) >= limit:
            return hits[0] + self.window_s - now
        hits.append(now)
        return None
