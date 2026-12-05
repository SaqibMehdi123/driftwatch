"""Unit tests - M5: metrics, significance, noise filter, drift engine."""

import pytest
from conftest import sample_repo

from driftwatch.db import repo as r
from driftwatch.m1_adapters.ingester import ingest_repo
from driftwatch.m2_suite.approval import approve_suite, create_draft
from driftwatch.m5_drift.engine import SMALL_SUITE_MARGIN_POINTS, DriftEngine, eval_drift
from driftwatch.m5_drift.metrics import dimension_deltas, pass_rate_ztest, significance
from driftwatch.m5_drift.noise import flaky_case_ids


class TestDimensionDeltas:
    def test_basic(self):
        d = dimension_deltas(
            {"correctness": 90.0, "security": 100.0},
            {"correctness": 70.0, "security": 100.0},
        )
        assert d["correctness"]["delta"] == -20.0
        assert d["security"]["delta"] == 0.0
        assert set(d) == {"correctness", "security"}  # absent dims skipped

    def test_none_when_both_missing(self):
        assert dimension_deltas({}, {}) == {}

    def test_new_dimension_delta_none(self):
        d = dimension_deltas({}, {"correctness": 50.0})
        assert d["correctness"]["delta"] is None
        assert d["correctness"]["current"] == 50.0


class TestZTest:
    def test_identical_pass_rates_not_significant(self):
        pairs = [(True, True)] * 8
        out = pass_rate_ztest(pairs)
        assert not out["significant"] and out["p_value"] == 1.0

    def test_full_flip_is_significant(self):
        pairs = [(True, False)] * 8
        out = pass_rate_ztest(pairs)
        assert out["significant"] and out["z"] < 0

    def test_one_flip_of_many_not_significant(self):
        pairs = [(True, True)] * 11 + [(True, False)]
        out = pass_rate_ztest(pairs)
        assert not out["significant"]

    def test_two_flips_borderline(self):
        pairs = [(True, False)] * 2 + [(True, True)] * 6
        out = pass_rate_ztest(pairs)
        # 8 cases, 2 flips: z ~ -1.51, p ~ 0.13 -> not significant (by design)
        assert out["n"] == 8
        assert out["p_value"] == pytest.approx(0.1318, abs=0.01)

    def test_min_pairs_floor(self):
        sig = significance([(True, False)] * 3, min_pairs=5)
        assert not sig["significant"]
        assert sig.get("note") == "below_min_pairs"

    def test_degraded_lower_z_sign(self):
        pairs = [(True, True)] * 4 + [(True, False)] * 4
        out = pass_rate_ztest(pairs)
        assert out["significant"] and out["z"] < 0


class TestNoiseFilter:
    def test_flaky_detected(self):
        history = {"c1": [True, True, True], "c2": [False, False], "c3": [True, False]}
        current = {"c1": False, "c2": False, "c3": True}
        flakes = flaky_case_ids(history, current)
        assert "c1" in flakes  # failed now but passed 3/3 recently
        assert "c2" not in flakes  # chronic failure
        assert "c3" not in flakes  # passing now

    def test_single_prior_pass_not_flaky(self):
        # only 1 historical run: >= 2 required
        flakes = flaky_case_ids({"c": [True]}, {"c": False})
        assert "c" not in flakes

    def test_majority_rule(self):
        # 1 pass / 1 fail history -> 0.5 pass rate < 0.6 -> not flake
        flakes = flaky_case_ids({"c": [True, False]}, {"c": False})
        assert "c" not in flakes


class TestEngineVerdicts:
    def _engine(self, **kw):
        return DriftEngine()

    def test_verdict_none(self):
        e = DriftEngine()
        verdict, _dim, _drop = e._verdict(
            {"correctness": {"delta": -1.0}}, significant=True
        )
        assert verdict == "none"

    def test_verdict_minor_at_5_points(self):
        verdict, dim, _ = DriftEngine()._verdict(
            {"correctness": {"delta": -5.0}}, significant=True
        )
        assert verdict == "minor"
        assert dim == "correctness"

    def test_verdict_major_significant_10(self):
        verdict, _, drop = DriftEngine()._verdict(
            {"correctness": {"delta": -10.0}}, significant=True
        )
        assert verdict == "major"
        assert drop == 10.0

    def test_unsignificant_10_stays_minor(self):
        verdict, _, _ = DriftEngine()._verdict(
            {"correctness": {"delta": -10.0}}, significant=False
        )
        assert verdict == "minor"

    def test_unsignificant_15_is_major(self):
        verdict, _, _ = DriftEngine()._verdict(
            {"correctness": {"delta": -(10.0 + SMALL_SUITE_MARGIN_POINTS)}},
            significant=False,
        )
        assert verdict == "major"

    def test_improvement_is_not_drift(self):
        verdict, _, _ = DriftEngine()._verdict(
            {"correctness": {"delta": +40.0}}, significant=True
        )
        assert verdict == "none"

    def test_worst_dimension_chosen(self):
        _verdict, dim, drop = DriftEngine()._verdict(
            {
                "security": {"delta": -3.0},
                "efficiency": {"delta": -25.0},
            },
            significant=True,
        )
        assert dim == "efficiency" and drop == 25.0


class TestEngineIntegration:
    async def _setup(self, session, org, model_client, vault, degraded_model: str = ""):
        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        draft = await create_draft(session, org.id, skills[0].id)
        result = await approve_suite(session, org.id, draft.id, "t")
        await session.commit()
        from driftwatch.m3_execution.runner import execute_run

        await execute_run(session, result["run"].id, model_client, vault)
        await session.commit()
        suite = await r.latest_suite(session, skills[0].id)
        update = await r.create_run(
            session, org.id, skills[0].id, suite.id, kind="update",
            trigger="model_update", model_id=degraded_model or "m1",
        )
        await session.commit()
        return skills[0], update

    async def test_major_drift_on_degraded_model(self, session, org, model_client,
                                                 vault, settings, monkeypatch):
        settings.mock_degraded_models = "drifted-model"
        skill, update = await self._setup(session, org, model_client, vault,
                                          degraded_model="drifted-model")
        from driftwatch.m3_execution.runner import execute_run

        await execute_run(session, update.id, model_client, vault)
        await session.commit()
        baseline = await r.latest_baseline(session, skill.id)
        out = await eval_drift(session, update.id, baseline.id)
        await session.commit()
        assert out["verdict"] == "major"
        assert out["alert"] is True  # major alerts immediately
        assert out["drop_points"] >= 10.0
        drifts, _ = await r.list_drift_evals(session, org.id)
        assert drifts[0].verdict == "major"

    async def test_no_drift_same_model(self, session, org, model_client, vault):
        skill, update = await self._setup(session, org, model_client, vault)
        from driftwatch.m3_execution.runner import execute_run

        await execute_run(session, update.id, model_client, vault)
        await session.commit()
        baseline = await r.latest_baseline(session, skill.id)
        out = await eval_drift(session, update.id, baseline.id)
        assert out["verdict"] == "none"
        assert not out["alert"]

    async def test_two_strike_minor_alerts_on_second(self, session, org, model_client,
                                                     vault):
        # a partially-degraded model: follows identity/description but not the
        # documented steps -> exactly one case fails -> MINOR drift, not major
        from driftwatch.m3_execution.model_client import (
            SKILL_BLOCK,
            MockModelClient,
            extract_description_words,
            extract_skill_name,
        )

        def partial(system, prompt):
            block = system.split(SKILL_BLOCK, 1)
            if len(block) == 2:
                name = extract_skill_name(block[1]) or "skill"
                words = " ".join(extract_description_words(block[1]))
                return f"SKILLED: {name} {words}"  # steps forgotten
            return "GENERIC: no skill content available."

        minor_client = MockModelClient(scripts={"minor-model": partial})

        skill, update = await self._setup(
            session, org, model_client, vault, degraded_model="minor-model"
        )
        from driftwatch.m3_execution.runner import execute_run

        await execute_run(session, update.id, minor_client, vault)
        await session.commit()
        baseline = await r.latest_baseline(session, skill.id)
        first = await eval_drift(session, update.id, baseline.id)
        await session.commit()
        assert first["verdict"] == "minor"
        assert first["strikes"] == 1
        assert first["alert"] is False  # two-strike policy: minor silences once

        suite = await r.latest_suite(session, skill.id)
        second = await r.create_run(
            session, org.id, skill.id, suite.id, kind="update", model_id="minor-model"
        )
        await session.commit()
        await execute_run(session, second.id, minor_client, vault)
        await session.commit()
        second_eval = await eval_drift(session, second.id, baseline.id)
        await session.commit()
        assert second_eval["verdict"] == "minor"
        assert second_eval["strikes"] == 2
        assert second_eval["alert"] is True  # second strike escalates

    async def test_drift_eval_enqueues_report(self, session, org, model_client, vault):
        skill, update = await self._setup(session, org, model_client, vault)
        from driftwatch.m3_execution.runner import execute_run

        await execute_run(session, update.id, model_client, vault)
        await session.commit()
        baseline = await r.latest_baseline(session, skill.id)
        await eval_drift(session, update.id, baseline.id)
        await session.commit()
        jobs = await r.list_jobs(session)
        assert any(j.type == "report_gen" for j in jobs)
