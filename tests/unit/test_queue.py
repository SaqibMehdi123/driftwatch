"""Unit tests - M3 queue semantics: dedupe, claim, backoff, dead-letter."""


from driftwatch.db import repo as r
from driftwatch.domain.types import now
from driftwatch.worker.service import tick_once


class TestQueue:
    async def test_dedupe_key_suppresses_duplicates(self, session):
        j1 = await r.enqueue_job(session, "run_suite", {"x": 1}, dedupe_key="dk")
        j2 = await r.enqueue_job(session, "run_suite", {"x": 2}, dedupe_key="dk")
        assert j1 and j2 is None

    async def test_claim_increments_attempts(self, session):
        await r.enqueue_job(session, "t", {})
        job = await r.claim_next_job(session, "w1", now())
        assert job.status == "claimed"
        assert job.attempts == 1
        assert job.locked_by == "w1"

    async def test_claim_respects_run_at(self, session):
        await r.enqueue_job(session, "t", {}, run_at=now() + 3600)
        assert await r.claim_next_job(session, "w1", now()) is None

    async def test_claim_fifo_order(self, session):
        await r.enqueue_job(session, "t1", {}, run_at=now() - 10)
        await r.enqueue_job(session, "t2", {})
        job = await r.claim_next_job(session, "w1", now())
        assert job.type == "t1"

    async def test_complete(self, session):
        await r.enqueue_job(session, "t", {})
        job = await r.claim_next_job(session, "w1", now())
        await r.complete_job(session, job.id, now())
        assert await r.queue_depth(session) == 0

    async def test_fail_retries_with_backoff(self, session):
        await r.enqueue_job(session, "t", {}, max_attempts=3)
        job = await r.claim_next_job(session, "w1", now())  # attempts = 1
        before = now()
        job = await r.fail_job(session, job, "boom", before, backoff_base_s=2.0)
        assert job.status == "queued"
        assert job.last_error == "boom"
        assert job.run_at > before  # backoff in the future
        assert job.attempts == 1

    async def test_dead_letter_after_max_attempts(self, session):
        await r.enqueue_job(session, "t", {}, max_attempts=2)
        job = await r.claim_next_job(session, "w1", now())  # attempts = 1
        job = await r.fail_job(session, job, "e1", now(), backoff_base_s=0)
        assert job.status == "queued"
        job = await r.claim_next_job(session, "w1", now() + 10)  # attempts = 2
        job = await r.fail_job(session, job, "e2", now() + 10, backoff_base_s=0)
        assert job.status == "dead"

    async def test_requeue_stale_claims(self, session):
        await r.enqueue_job(session, "t", {})
        job = await r.claim_next_job(session, "w1", now())
        # not stale yet
        assert await r.requeue_stale_claims(session, 300.0, now()) == 0
        # stale after window
        assert await r.requeue_stale_claims(
            session, 300.0, now() + 301
        ) == 1
        job2 = await r.claim_next_job(session, "w2", now() + 302)
        assert job2.id == job.id

    async def test_unknown_handler_dead_letters(self, db, session, settings):
        settings.job_backoff_base_s = 0.0  # no backoff -> retries claim immediately

        async def job_state():
            # fresh session: the worker commits on separate connections, and a
            # long-lived read snapshot would see stale state
            async with db.session() as s:
                jobs = await r.list_jobs(s)
                return jobs[0]

        await r.enqueue_job(session, "no_such_type", {})
        await session.commit()
        result = await tick_once(db, "w1")
        assert result["status"] == "failed"
        assert (await job_state()).status == "queued"  # first failure -> retry
        # exhaust attempts
        for _ in range(4):
            await tick_once(db, "w1")
        job = await job_state()
        assert job.status == "dead"
        async with db.session() as s:
            events = await r.undelivered_events(s)
            assert any(e.type == "job.dead_letter" for e in events)

    async def test_handler_result_committed(self, db, session):
        # simple roundtrip with a real handler (maintenance cleans limits)
        await r.enqueue_job(session, "maintenance", {}, run_at=now() - 1)
        await session.commit()
        result = await tick_once(db, "w1")
        assert result["status"] == "done"
        assert "cleaned" in result["result"]
