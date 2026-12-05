"""Integration test - worker semantics and concurrency/scale.

- concurrent workers never double-claim (every run executed exactly once)
- a fleet release fans out and processes correctly under parallelism
- the API sustains concurrent traffic
- drift/report chain completes for a large fleet
"""

import asyncio
import time

import pytest
from conftest import sample_repo

from driftwatch.db import repo as r
from driftwatch.domain.types import now
from driftwatch.m1_adapters.ingester import ingest_repo
from driftwatch.m2_suite.approval import approve_suite, create_draft
from driftwatch.m4_watch.detector import process_releases
from driftwatch.m4_watch.feeds import Release
from driftwatch.worker.service import tick_once

pytestmark = [pytest.mark.integration]


async def drain(db, workers=4, limit=3000):
    """Run N concurrent workers until the queue is empty."""
    async def worker_loop(wid):
        processed = 0
        while True:
            res = await tick_once(db, wid)
            if res is None:
                return processed
            processed += 1
            if processed > limit:
                return processed

    total = await asyncio.gather(*[worker_loop(f"w{i}") for i in range(workers)])
    return sum(total)


class TestWorkerConcurrency:
    async def test_no_double_claim_under_parallelism(self, db, session, org):
        # 30 independent jobs (deliver_events: no self-rescheduling), 8 workers
        for i in range(30):
            await r.enqueue_job(session, "deliver_events", {},
                                dedupe_key=f"m{i}", run_at=now() - 1)
        await session.commit()
        processed = await drain(db, workers=8)
        assert processed == 30
        async with db.session() as s:
            jobs = await r.list_jobs(s)
            assert len(jobs) == 30
            assert all(j.status == "done" for j in jobs)
            # every job claimed exactly once (double claims would show > 1)
            assert all(j.attempts == 1 for j in jobs)

    async def test_fleet_release_scale(self, db, session, org, settings):
        """40 skills x 8 cases: full fan-out through update->drift->report."""
        n_skills = 40
        snap = sample_repo(skills=n_skills)
        report = await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        assert len(report.upserted) == n_skills

        skills, _ = await r.list_skills(session, org.id, limit=1000)
        for skill in skills:
            draft = await create_draft(session, org.id, skill.id)
            await approve_suite(session, org.id, draft.id, "scale")
        await session.commit()

        started = time.monotonic()
        await drain(db, workers=8)  # baselines
        baseline_secs = time.monotonic() - started

        release = Release("anthropic", "claude-4-7", "v-scale", now())
        summary = await process_releases(session, [release])
        await session.commit()
        assert summary["jobs"] == n_skills

        settings.mock_degraded_models = "claude-4-7"
        started = time.monotonic()
        processed = await drain(db, workers=8)
        update_secs = time.monotonic() - started

        # 40 updates + 40 drift evals + 40 reports (+ rescheduled maintenance)
        assert processed >= n_skills * 3

        async with db.session() as s:
            runs, total = await r.list_runs(s, org.id, kind="update", limit=1000)
            assert total == n_skills
            assert all(x.status == "succeeded" for x in runs)
            # every run was executed exactly once (stats set, one case set)
            drifts, dtotal = await r.list_drift_evals(s, org.id, limit=1000)
            assert dtotal == n_skills
            assert all(d.verdict == "major" for d in drifts)
            _reports_rows, rtotal = await r.list_reports(s, org.id, limit=1000)
            assert rtotal == n_skills

        # performance shape: 40 skills through the full chain on sqlite in CI
        assert baseline_secs < 120
        assert update_secs < 120
        print(f"\nscale run: {n_skills} skills, baseline {baseline_secs:.1f}s, "
              f"update-chain {update_secs:.1f}s")

    async def test_run_once_semantics(self, db, session, org, model_client, vault):
        """A failed run heals on job retry: the worker resets it to queued,
        clears partial results and re-executes with a healthy client."""
        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        draft = await create_draft(session, org.id, skills[0].id)
        result = await approve_suite(session, org.id, draft.id, "t")
        await session.commit()
        run_id = result["run"].id

        from driftwatch.m3_execution.model_client import ModelError

        class Broken:
            async def complete(self, *a, **kw):
                raise ModelError("upstream 503")

        from driftwatch.m3_execution.runner import execute_run

        out = await execute_run(session, run_id, Broken(), vault)
        await session.commit()
        assert out["status"] == "failed"

        # the queued run_suite job retries -> worker re-executes with the
        # default (healthy) client -> the run heals to succeeded
        res = await tick_once(db, "w1")
        assert res["type"] == "run_suite"
        assert res["status"] == "done"
        async with db.session() as s:
            run = await r.get_run(s, run_id)
            assert run.status == "succeeded"
            cases = await r.list_case_results(s, run_id)
            assert len(cases) == 8  # complete, clean result set


class TestApiUnderLoad:
    async def test_concurrent_api_reads(self, app_client, fake_github):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "LOAD", "slug": "load"}, headers=ADMINX
        )).json()
        auth = {"Authorization": f"Bearer {org['api_token']}"}
        await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=auth,
        )

        async def hit(i):
            resp = await app_client.get(
                "/api/v1/skills", params={"offset": i % 2}, headers=auth
            )
            return resp.status_code

        codes = await asyncio.gather(*[hit(i) for i in range(50)])
        assert codes.count(200) == 50


ADMINX = {"X-Admin-Key": "test-admin-key"}
