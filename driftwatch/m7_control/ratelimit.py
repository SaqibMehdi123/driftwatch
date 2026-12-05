"""DB-backed fixed-window rate limiting (M7).

Correct across replicas: counters live in the DB (one row per token per
window). Expired windows are cleaned by a background maintenance job.
Fails open only under pathological contention (alarms cover that).
"""

from __future__ import annotations

from ..db import repo as r


class RateLimitExceeded(Exception):
    def __init__(self, limit: int, retry_after_s: float):
        self.limit = limit
        self.retry_after_s = retry_after_s
        super().__init__(f"rate limit exceeded: {limit}/min")


class RateLimiter:
    def __init__(self, read_per_min: int, write_per_min: int):
        self.read_per_min = read_per_min
        self.write_per_min = write_per_min

    async def check(self, s: r.AsyncSession, token_id: str, write: bool, when: float) -> None:
        limit = self.write_per_min if write else self.read_per_min
        allowed, _remaining = await r.consume_rate_limit(
            s, token_id, when, limit, window_s=60.0
        )
        if not allowed:
            raise RateLimitExceeded(limit, retry_after_s=60.0)
