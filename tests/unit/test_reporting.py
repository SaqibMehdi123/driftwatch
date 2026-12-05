"""Unit tests - M6: badges, attestations, reports, matrix, markdown render."""

import pytest

from driftwatch.db import repo as r
from driftwatch.m6_reporting.badges import (
    badge_svg,
    canonical_json,
    make_attestation,
    verify_attestation,
)
from driftwatch.m6_reporting.render import render_markdown
from driftwatch.m6_reporting.reports import (
    build_drift_report,
    compatibility_matrix,
    verdict_to_badge,
)


class TestBadges:
    def test_svg_states(self):
        for state, label in [
            ("pass", "verified"), ("warn", "drift: minor"),
            ("fail", "drift: major"), ("unknown", "unknown"),
        ]:
            svg = badge_svg(state)
            assert svg.startswith("<svg")
            assert label in svg
            assert "svg" in svg

    def test_unknown_state_falls_back(self):
        assert "unknown" in badge_svg("garbage")

    def test_custom_label(self):
        assert ">my-skill<" in badge_svg("pass", label="my-skill")


class TestAttestations:
    def test_make_and_verify(self):
        payload = {"b": 2, "a": [1, 2, 3]}
        sig = make_attestation(payload, "secret-1")
        assert len(sig) == 64
        assert verify_attestation(payload, "secret-1", sig)

    def test_tamper_detected(self):
        payload = {"x": 1}
        sig = make_attestation(payload, "s")
        assert not verify_attestation({"x": 2}, "s", sig)

    def test_wrong_secret(self):
        payload = {"x": 1}
        sig = make_attestation(payload, "s1")
        assert not verify_attestation(payload, "s2", sig)

    def test_empty_secret_rejected(self):
        with pytest.raises(ValueError):
            make_attestation({}, "")

    def test_canonical_json_stable(self):
        assert canonical_json({"a": 1, "b": 2}) == canonical_json({"b": 2, "a": 1})


class TestVerdictToBadge:
    def test_mapping(self):
        assert verdict_to_badge("none") == "pass"
        assert verdict_to_badge("minor") == "warn"
        assert verdict_to_badge("major") == "fail"
        assert verdict_to_badge("weird") == "unknown"


class TestRender:
    def _payload(self):
        return {
            "skill": {"name": "monthly-close"},
            "run": {"model_id": "claude-4-7", "id": "run-1", "kind": "update"},
            "worst": {"dimension": "correctness", "drop_points": 25.0},
            "verdict": "major",
            "significant": False,
            "strikes": 1,
            "dimensions": {
                "correctness": {"baseline": 100.0, "current": 75.0, "delta": -25.0},
            },
            "failing_cases": [{"case_id": "c1", "flake_suspected": False}],
            "generated_at": 1796000000.0,
            "signature": "abc123",
        }

    def test_markdown_sections(self):
        md = render_markdown(self._payload())
        assert "# Drift Report: monthly-close" in md
        assert "**Verdict:** MAJOR" in md
        assert "**Worst dimension:** correctness (25.0 points)" in md
        assert "| correctness | 100.0 | 75.0 | -25.0 |" in md
        assert "- `c1`" in md

    def test_markdown_no_failures(self):
        payload = self._payload()
        payload["failing_cases"] = []
        md = render_markdown(payload)
        assert "All cases passed." in md

    def test_flake_flagged(self):
        payload = self._payload()
        payload["failing_cases"] = [{"case_id": "cx", "flake_suspected": True}]
        assert "(flake suspected)" in render_markdown(payload)


class TestReports:
    async def _pipeline(self, session, org, model_client, vault, degraded: bool):
        from conftest import sample_repo

        from driftwatch.m1_adapters.ingester import ingest_repo
        from driftwatch.m2_suite.approval import approve_suite, create_draft
        from driftwatch.m3_execution.runner import execute_run
        from driftwatch.m5_drift.engine import eval_drift

        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        draft = await create_draft(session, org.id, skills[0].id)
        result = await approve_suite(session, org.id, draft.id, "t")
        await session.commit()
        await execute_run(session, result["run"].id, model_client, vault)
        await session.commit()
        suite = await r.latest_suite(session, skills[0].id)
        update = await r.create_run(
            session, org.id, skills[0].id, suite.id, kind="update",
            model_id="drifted" if degraded else "same",
        )
        await session.commit()
        await execute_run(session, update.id, model_client, vault)
        await session.commit()
        baseline = await r.latest_baseline(session, skills[0].id)
        drift = await eval_drift(session, update.id, baseline.id)
        await session.commit()
        return skills[0], update, baseline, drift

    async def test_build_drift_report_signed(self, session, org, model_client, vault):
        skill, update, _baseline, drift = await self._pipeline(
            session, org, model_client, vault, degraded=False
        )
        payload = await build_drift_report(session, update.id, drift["drift_eval_id"],
                                          "secret-1")
        assert payload["verdict"] in ("none", "minor", "major")
        assert payload["skill"]["id"] == skill.id
        assert payload["run"]["model_id"] == "same"
        # signature verifies against the canonical payload
        sig = payload.pop("signature")
        assert verify_attestation(payload, "secret-1", sig)
        # tamper breaks it
        payload["verdict"] = "major"
        assert not verify_attestation(payload, "secret-1", sig)

    async def test_compatibility_matrix(self, session, org, model_client, vault):
        skill, _update, _baseline, _drift = await self._pipeline(
            session, org, model_client, vault, degraded=False
        )
        matrix = await compatibility_matrix(session, org.id)
        assert matrix["total"] >= 1
        entry = matrix["skills"][0]
        assert entry["skill_id"] == skill.id
        assert entry["has_baseline"] is True
        assert entry["baseline_dimensions"]["correctness"] == 100.0
        assert len(entry["models"]) == 1
        assert entry["models"][0]["badge"] in ("pass", "warn", "fail")
