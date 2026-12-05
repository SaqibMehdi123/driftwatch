"""Integration test - the full pipeline through the real worker path.

Covers the whole M1..M6 flow with real queue execution:
ingest -> draft -> approve -> baseline (worker) -> release (M4 fan-out) ->
update runs (worker, degraded model) -> drift eval (worker) -> report
(worker) -> events. This is the same path production traffic takes.
"""

import pytest
from conftest import sample_repo

from driftwatch.db import repo as r
from driftwatch.domain.types import now
from driftwatch.m1_adapters.ingester import ingest_repo
from driftwatch.m2_suite.approval import approve_suite, create_draft
from driftwatch.m4_watch.detector import process_releases
from driftwatch.m4_watch.feeds import Release
from driftwatch.worker.service import tick_once

pytestmark = pytest.mark.integration


async def drain(db, limit=500):
    """Run worker ticks until the queue is empty. Returns summaries."""
    out = []
    for _ in range(limit):
        async with db.session() as s:
            if await r.queue_depth(s) == 0:
                break
        res = await tick_once(db, "test-worker")
        if res:
            out.append(res)
    return out


class TestFullPipeline:
    async def test_update_drift_end_to_end(self, db, session, org, settings):
        # ---- 1. ingest
        snap = sample_repo(skills=2)
        report = await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        assert len(report.upserted) == 2

        # ---- 2. draft + approve suites (queues baseline run_suite jobs)
        skills, _ = await r.list_skills(session, org.id)
        for skill in skills:
            draft = await create_draft(session, org.id, skill.id)
            await approve_suite(session, org.id, draft.id, "tester")
        await session.commit()

        # ---- 3. worker executes baselines + captures baseline snapshots
        results = await drain(db)
        kinds = [res["type"] for res in results]
        assert kinds.count("run_suite") >= 2
        async with db.session() as s:
            baselines = 0
            for skill in skills:
                base = await r.latest_baseline(s, skill.id)
                if base:
                    baselines += 1
                    assert base.snapshot["dimensions"]["correctness"] == 100.0
        assert baselines == 2

        # ---- 4. provider release -> M4 fan-out (update runs per skill)
        release = Release(
            provider="anthropic", model_id="claude-4-7",
            version="2026-12-05", released_at=now(),
        )
        summary = await process_releases(session, [release])
        await session.commit()
        assert summary["new_releases"] == 1
        assert summary["triggers"] == 1
        assert summary["jobs"] == 2

        # ---- 5. degrade the new model and let the worker drain everything
        settings.mock_degraded_models = "claude-4-7"
        results = await drain(db)
        kinds = [res["type"] for res in results]
        assert kinds.count("run_suite") == 2   # update runs
        assert kinds.count("drift_eval") == 2   # verdicts
        assert kinds.count("report_gen") == 2   # signed reports
        assert all(res["status"] == "done" for res in results)

        # ---- 6. verify outcomes
        async with db.session() as s:
            runs, _ = await r.list_runs(s, org.id, kind="update")
            assert len(runs) == 2
            assert all(x.status == "succeeded" for x in runs)

            drifts, _ = await r.list_drift_evals(s, org.id)
            assert len(drifts) == 2
            assert all(d.verdict == "major" for d in drifts)
            assert all(d.strikes == 1 for d in drifts)

            reports_rows, total = await r.list_reports(s, org.id)
            assert total == 2
            assert all(x.badge_state == "fail" for x in reports_rows)

            # alert events fired (major alerts immediately)
            events = await r.undelivered_events(s, limit=100)
            assert any(e.type == "drift.alert" for e in events)

            # badge verification round-trips
            from driftwatch.m6_reporting.badges import verify_attestation

            for rep in reports_rows:
                payload = {k: v for k, v in rep.payload.items() if k != "signature"}
                assert verify_attestation(
                    payload, settings.secret_key.get_secret_value(), rep.signature
                )

    async def test_demo_function_full_run(self, settings):
        """The CLI demo exercises the identical path on a throwaway DB."""
        from driftwatch.demo import run_demo

        result = await run_demo(quiet=True)
        assert result["ok"] is True
        assert len(result["skills"]) == 2
        assert all(v["verdict"] == "major" for v in result["skills"].values())
        assert result["sample_badge"] == "fail"
        # compatibility matrix has both skills, both models
        models = {m["model_id"] for s in result["matrix"]["skills"] for m in s["models"]}
        assert "claude-4-7" in models
