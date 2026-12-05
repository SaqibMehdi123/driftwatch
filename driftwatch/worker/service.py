"""Worker loop (M3 ops).

Production notes:
- Run one process per core; each claims jobs transactionally (SKIP LOCKED on
  Postgres), so adding workers scales horizontally with no coordination.
- Every job commits or fails atomically; backoff/dead-letter handled by the
  queue; dead letters emit ``job.dead_letter`` events for ops alerting.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal

from ..config import get_settings
from ..db import Database, migrate
from ..db import repo as r
from ..domain.types import now
from ..log import bind_logger, configure_logging
from .jobs import HANDLERS, ensure_startup_jobs

log = bind_logger(__name__, module="worker")


async def tick_once(db: Database, worker_id: str) -> dict | None:
    """Claim and execute exactly one job. Returns the job summary or None.

    Claim is committed BEFORE the handler runs (durable-queue semantics: a
    crashed worker leaves a claimed job that stale-claim recovery requeues,
    and attempts always count real tries). Handler failures mark the job
    failed with backoff / dead-letter via a separate transaction."""
    settings = get_settings()

    # 1. claim (own committed transaction)
    async with db.session() as s:
        job = await r.claim_next_job(s, worker_id, now())
        if job is None:
            return None
        job_id, job_type, job_org = job.id, job.type, (job.payload or {}).get("org_id")
        attempt_count = job.attempts
        await s.commit()

    # 2. execute (fresh session; job instance stays readable: no expire on commit)
    async with db.session() as s:
        handler = HANDLERS.get(job_type)
        try:
            if handler is None:
                raise KeyError(f"no handler for job type: {job_type}")
            result = await handler(s, job)
            await r.complete_job(s, job_id, now())
            await s.commit()
            log.info("job done", extra_fields={
                "job_id": job_id, "job_type": job_type, "worker": worker_id,
            })
            return {"id": job_id, "type": job_type, "status": "done", "result": result}
        except Exception as e:
            err_text = str(e)[:300]
            await s.rollback()
            async with db.session() as s2:
                fresh = await s2.get(r.m.Job, job_id)
                if fresh is not None:
                    dead = await r.fail_job(
                        s2, fresh, str(e), now(),
                        backoff_base_s=settings.job_backoff_base_s,
                    )
                    if dead.status == "dead":
                        await r.create_event(
                            s2,
                            job_org,
                            "job.dead_letter",
                            {"job_id": job_id, "job_type": job_type,
                             "error": str(e)[:500]},
                        )
                    await s2.commit()
            log.error("job failed", exc_info=True, extra_fields={
                "job_id": job_id, "job_type": job_type, "attempt": attempt_count,
                "error": err_text,
            })
            return {"id": job_id, "type": job_type, "status": "failed",
                    "error": err_text}


async def run_worker(
    db: Database | None = None,
    worker_id: str | None = None,
    max_jobs: int | None = None,
    idle_exit: bool = False,
) -> int:
    """Run the worker loop. Returns the number of jobs processed."""
    settings = get_settings()
    configure_logging(settings.log_level)
    db = db or Database.create()
    await migrate(db.engine)
    wid = worker_id or settings.worker_id

    async with db.session() as s:
        await ensure_startup_jobs(s)
        await s.commit()

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):  # pragma: no cover - process mode
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    processed = 0
    log.info("worker started", extra_fields={"worker_id": wid})
    try:
        while not stop.is_set():
            done = await tick_once(db, wid)
            if done is not None:
                processed += 1
                if max_jobs is not None and processed >= max_jobs:
                    break
                continue
            if max_jobs is not None:
                break
            if idle_exit:
                break
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    stop.wait(), timeout=settings.worker_poll_interval_s
                )
    finally:
        if db is None:
            await db.dispose()
    log.info("worker stopped", extra_fields={"worker_id": wid, "processed": processed})
    return processed
