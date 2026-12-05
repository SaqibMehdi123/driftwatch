"""Queue facade (M3). Thin, typed surface over the durable job table.

Semantics:
- ``enqueue``: durable insert; ``dedupe_key`` suppresses duplicate fan-out
- ``claim``: exactly-once handoff to a worker (dialect-aware, see repo)
- ``fail``: exponential backoff retry, dead-letter after ``max_attempts``
- ``requeue_stale``: crash recovery for jobs claimed by dead workers
- dead-letter events land in the event outbox for ops webhooks
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings
from ..db import repo as r
from ..domain.types import now


class JobQueue:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

    async def enqueue(
        self,
        s: AsyncSession,
        type_: str,
        payload: dict,
        run_at: float | None = None,
        max_attempts: int | None = None,
        dedupe_key: str | None = None,
    ) -> str | None:
        """Enqueue; returns job id, or None when deduped."""
        job = await r.enqueue_job(
            s,
            type_,
            payload,
            run_at=run_at,
            max_attempts=max_attempts or self.settings.job_max_attempts,
            dedupe_key=dedupe_key,
        )
        return job.id if job else None

    async def claim(self, s: AsyncSession, worker_id: str | None = None) -> r.m.Job | None:
        return await r.claim_next_job(s, worker_id or self.settings.worker_id, now())

    async def complete(self, s: AsyncSession, job_id: str) -> None:
        await r.complete_job(s, job_id, now())

    async def fail(self, s: AsyncSession, job, error: str) -> bool:
        """Mark failure; returns True if the job was dead-lettered."""
        job = await r.fail_job(
            s, job, error, now(), backoff_base_s=self.settings.job_backoff_base_s
        )
        if job.status == "dead":
            await r.create_event(
                s,
                job.payload.get("org_id"),
                "job.dead_letter",
                {"job_id": job.id, "type": job.type, "error": error[:500]},
            )
            return True
        return False

    async def requeue_stale(self, s: AsyncSession, older_than_s: float = 300.0) -> int:
        return await r.requeue_stale_claims(s, older_than_s, now())

    async def depth(self, s: AsyncSession) -> int:
        return await r.queue_depth(s)


from ..config import get_settings  # noqa: E402  (kept at bottom intentionally)
