"""Report building (M6)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..db import repo as r
from ..domain.types import BadgeState, now
from .badges import make_attestation


def verdict_to_badge(verdict: str) -> str:
    return {
        "none": BadgeState.PASS.value,
        "minor": BadgeState.WARN.value,
        "major": BadgeState.FAIL.value,
    }.get(verdict, BadgeState.UNKNOWN.value)


async def build_drift_report(
    s: AsyncSession,
    run_id: str,
    drift_eval_id: str,
    secret: str,
) -> dict:
    """Assemble the full drift-report payload + signature."""
    run = await r.get_run(s, run_id)
    drift = await s.get(r.m.DriftEval, drift_eval_id)
    if not run or not drift:
        raise KeyError(f"run/drift eval missing: {run_id}/{drift_eval_id}")
    skill = await r.get_skill(s, run.skill_id)
    baseline = await s.get(r.m.Baseline, drift.baseline_id)
    case_rows = await r.list_case_results(s, run_id)
    flaky = set(drift.dimensions.get("flaky_cases", []))

    failing: list[dict] = []
    for row in case_rows:
        if row.passed:
            continue
        failing.append(
            {
                "case_id": row.case_id,
                "flake_suspected": row.case_id in flaky,
                "output_excerpt": (row.output_excerpt or "")[:200],
            }
        )

    payload: dict[str, Any] = {
        "kind": "drift",
        "skill": {
            "id": skill.id if skill else run.skill_id,
            "name": skill.name if skill else "",
            "path": skill.path if skill else "",
            "source_ref": skill.source_ref if skill else "",
        },
        "run": {
            "id": run.id,
            "kind": run.kind,
            "trigger": run.trigger,
            "model_id": run.model_id,
            "model_release_id": run.model_release_id,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
        },
        "baseline": {
            "id": baseline.id if baseline else None,
            "model_id": baseline.model_id if baseline else "",
            "dimensions": baseline.snapshot.get("dimensions", {}) if baseline else {},
        },
        "dimensions": drift.dimensions.get("deltas", {}),
        "worst": drift.dimensions.get("worst", {}),
        "verdict": drift.verdict,
        "significant": bool(drift.significant),
        "strikes": drift.strikes,
        "failing_cases": failing,
        "flake_suspected_count": sum(1 for f in failing if f["flake_suspected"]),
        "generated_at": now(),
    }
    signature = make_attestation(payload, secret)
    return payload | {"signature": signature}


async def build_report_row(s: AsyncSession, report: r.m.Report) -> dict:
    """Report model -> API response row."""
    return {
        "id": report.id,
        "skill_id": report.skill_id,
        "run_id": report.run_id,
        "kind": report.kind,
        "badge_state": report.badge_state,
        "signature": report.signature,
        "created_at": report.created_at,
        "payload": report.payload,
    }


async def compatibility_matrix(
    s: AsyncSession, org_id: str, limit: int = 500
) -> dict:
    """Fleet view: per skill, per model, latest badge + delta summary.

    Shape::

        {"skills": [
           {"skill_id", "skill_name", "models": [
              {"model_id", "verdict", "badge", "run_id", "checked_at"}]},
           ...]}
    """
    skills, total = await r.list_skills(s, org_id, active=True, limit=limit)
    out: list[dict] = []
    for skill in skills:
        drifts, _ = await r.list_drift_evals(s, org_id, skill_id=skill.id, limit=100)
        models: dict[str, dict] = {}
        for d in drifts:  # newest first from repo ordering
            run = await r.get_run(s, d.run_id)
            if not run:
                continue
            key = run.model_id or "default"
            if key in models:
                continue
            worst = (d.dimensions or {}).get("worst", {})
            models[key] = {
                "model_id": key,
                "verdict": d.verdict,
                "badge": verdict_to_badge(d.verdict),
                "run_id": d.run_id,
                "checked_at": d.created_at,
                "drop_points": worst.get("drop_points"),
            }
        baseline = await r.latest_baseline(s, skill.id)
        out.append(
            {
                "skill_id": skill.id,
                "skill_name": skill.name,
                "has_baseline": baseline is not None,
                "baseline_dimensions": baseline.snapshot.get("dimensions", {})
                if baseline else {},
                "models": list(models.values()),
            }
        )
    return {"skills": out, "total": total, "generated_at": now()}
