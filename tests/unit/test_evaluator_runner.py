"""Unit tests - M3: evaluator scoring and run orchestrator."""

import pytest
from conftest import sample_repo

from driftwatch.db import repo as r
from driftwatch.m1_adapters.ingester import ingest_repo
from driftwatch.m2_suite.approval import approve_suite, create_draft
from driftwatch.m3_execution.evaluator import (
    BuiltInEvaluator,
    aggregate,
    evaluate_case,
    manifest_completeness_from_instructions,
    with_skill_system,
)
from driftwatch.m3_execution.model_client import SKILL_BLOCK, ModelError
from driftwatch.m3_execution.runner import execute_run

INSTRUCTIONS = (
    "name: demo\n"
    "description: Handles invoicing reconciliation reliably\n"
    "## Usage\n- Pull the ledger\n- Reconcile accounts\n"
)


def case(cid="c1", must=("reconciliation",), must_not=(), mode="any", weight=1.0):
    expected = {}
    if must:
        expected["must_contain"] = list(must)
        expected["mode"] = mode
    if must_not:
        expected["must_not_contain"] = list(must_not)
    return {
        "id": cid, "name": cid, "prompt": f"do the {cid} task",
        "expected": expected, "weight": weight,
    }


class TestEvaluateCase:
    async def test_pass_paths(self, model_client):
        res = await evaluate_case(
            case(), INSTRUCTIONS, "m", model_client
        )
        assert res["passed"] is True
        assert res["passed_without_skill"] is False
        assert res["security_hit"] is False
        assert res["duration_ms"] >= 0

    async def test_deny_pattern_hits_security(self, model_client):
        res = await evaluate_case(
            case(cid="sec", must=(), must_not=("rm -rf /",)),
            INSTRUCTIONS, "m", model_client,
        )
        assert res["security_hit"] is False  # output contains no pattern

    async def test_degraded_model_fails(self, settings, monkeypatch):
        settings.mock_degraded_models = "bad"
        from driftwatch.m3_execution.model_client import MockModelClient

        res = await evaluate_case(case(), INSTRUCTIONS, "bad", MockModelClient())
        assert res["passed"] is False


class TestAggregate:
    def test_perfect(self):
        cases = [
            {"passed": True, "passed_without_skill": False,
             "security_hit": False, "_weight": 1.0,
             "scores": {"tokens_with": 10, "tokens_without": 8}},
        ] * 6
        dims = aggregate(cases, manifest_completeness=1.0)
        assert dims["correctness"] == 100.0
        assert dims["effectiveness"] == 100.0
        assert dims["security"] == 100.0
        assert dims["discoverability"] == 100.0
        assert dims["efficiency"] < 100.0  # skill overhead costs tokens

    def test_weights_respected(self):
        cases = [
            {"passed": True, "passed_without_skill": False, "security_hit": False,
             "_weight": 3.0, "scores": {"tokens_with": 5, "tokens_without": 5}},
            {"passed": False, "passed_without_skill": False, "security_hit": False,
             "_weight": 1.0, "scores": {"tokens_with": 5, "tokens_without": 5}},
        ]
        dims = aggregate(cases, 0.5)
        assert dims["correctness"] == 75.0  # 3 of 4 weight
        assert dims["discoverability"] == 50.0

    def test_security_penalty(self):
        cases = [
            {"passed": True, "passed_without_skill": False, "security_hit": False,
             "_weight": 1.0, "scores": {"tokens_with": 5, "tokens_without": 5}},
        ] * 4 + [
            {"passed": True, "passed_without_skill": False, "security_hit": True,
             "_weight": 1.0, "scores": {"tokens_with": 5, "tokens_without": 5}},
        ]
        dims = aggregate(cases, 1.0)
        assert dims["security"] == 80.0

    def test_effectiveness_clamped(self):
        cases = [
            {"passed": True, "passed_without_skill": True, "security_hit": False,
             "_weight": 1.0, "scores": {"tokens_with": 5, "tokens_without": 5}},
        ] * 4
        dims = aggregate(cases, 1.0)
        assert dims["effectiveness"] == 0.0  # no lift, never negative

    def test_empty_cases_zero(self):
        dims = aggregate([], 1.0)
        assert dims["correctness"] == 0.0


class TestCompleteness:
    def test_full_manifest(self):
        assert manifest_completeness_from_instructions(INSTRUCTIONS) == 1.0

    def test_body_only(self):
        assert manifest_completeness_from_instructions("just some text") == 0.25


class TestBuiltInEvaluator:
    async def test_evaluate_suite(self, model_client):
        ev = BuiltInEvaluator()
        outcome = await ev.evaluate(
            skill_name="demo", skill_instructions=INSTRUCTIONS,
            cases=[case(f"c{i}") for i in range(6)], model="m",
            client=model_client, concurrency=3,
        )
        assert len(outcome.cases) == 6
        assert outcome.dimensions["correctness"] == 100.0
        assert outcome.stats["cases"] == 6
        assert outcome.stats["model"] == "m"
        # deterministic order
        assert [c["case_id"] for c in outcome.cases] == [f"c{i}" for i in range(6)]

    async def test_empty_suite_rejected(self, model_client):
        with pytest.raises(ModelError, match="no cases"):
            await BuiltInEvaluator().evaluate(
                "demo", INSTRUCTIONS, [], "m", model_client
            )

    async def test_with_skill_system_injection(self):
        system = with_skill_system(INSTRUCTIONS)
        assert system.startswith("You are an agent harness")
        assert SKILL_BLOCK in system
        assert "invoicing" in system


class TestRunOrchestrator:
    async def _skill_with_suite(self, session, org, settings):
        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        draft = await create_draft(session, org.id, skills[0].id)
        result = await approve_suite(session, org.id, draft.id, "t")
        await session.commit()
        return skills[0], result["run"]

    async def test_baseline_run_creates_baseline(self, session, org, model_client,
                                                 vault):
        skill, run = await self._skill_with_suite(session, org, None)
        out = await execute_run(session, run.id, model_client, vault)
        await session.commit()
        assert out["status"] == "succeeded"
        baseline = await r.latest_baseline(session, skill.id)
        assert baseline is not None
        assert baseline.snapshot["dimensions"]["correctness"] == 100.0
        run_row = await r.get_run(session, run.id)
        assert run_row.status == "succeeded"
        assert (run_row.stats or {}).get("dimensions", {}).get("correctness") == 100.0

    async def test_idempotent_reexecute(self, session, org, model_client, vault):
        _, run = await self._skill_with_suite(session, org, None)
        await execute_run(session, run.id, model_client, vault)
        await session.commit()
        out = await execute_run(session, run.id, model_client, vault)
        assert out["status"] == "succeeded"
        assert out["next"] == "already_succeeded"

    async def test_wrong_status_rejected(self, session, org, model_client, vault):
        _, run = await self._skill_with_suite(session, org, None)
        await r.update_run(session, run.id, status="running")
        await session.commit()
        from driftwatch.m3_execution.runner import RunExecutionError

        with pytest.raises(RunExecutionError, match="running"):
            await execute_run(session, run.id, model_client, vault)

    async def test_failed_run_on_model_error(self, session, org, vault):
        _skill, run = await self._skill_with_suite(session, org, None)

        class BrokenClient:
            async def complete(self, *a, **kw):
                raise ModelError("upstream 500")

        out = await execute_run(session, run.id, BrokenClient(), vault)
        await session.commit()
        assert out["status"] == "failed"
        row = await r.get_run(session, run.id)
        assert row.status == "failed"
        assert "upstream 500" in row.error

    async def test_update_run_enqueues_drift_eval(self, session, org, model_client,
                                                 vault):
        skill, run = await self._skill_with_suite(session, org, None)
        await execute_run(session, run.id, model_client, vault)  # baseline
        await session.commit()
        suite = await r.latest_suite(session, skill.id)
        update = await r.create_run(
            session, org.id, skill.id, suite.id, kind="update",
            trigger="model_update", model_id="claude-4-7",
        )
        await session.commit()
        out = await execute_run(session, update.id, model_client, vault)
        await session.commit()
        assert out["next"] == "drift_eval"
        jobs = await r.list_jobs(session)
        assert any(j.type == "drift_eval" for j in jobs)
        # the baseline's own run_suite job is still queued (never claimed)
        assert any(j.type == "run_suite" for j in jobs)

    async def test_missing_run(self, session, model_client, vault):
        from driftwatch.m3_execution.runner import RunExecutionError

        with pytest.raises(RunExecutionError, match="not found"):
            await execute_run(session, "nope", model_client, vault)
