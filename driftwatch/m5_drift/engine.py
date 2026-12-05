"""Drift engine (M5): verdicts, significance gate, two-strike policy.

Verdict rules (defaults from settings):
- major: a dimension dropped >= ``major_drop_points`` AND the drop is
  significant (z-test on paired case outcomes when enough pairs exist; for
  small suites, significance requires an extra safety margin).
- minor: a dimension dropped >= ``minor_drop_points`` (not significant enough
  for major).
- none: otherwise.

Two-strike policy: a minor verdict escalates to alerting only on its second
consecutive occurrence. Major always alerts immediately.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import repo as r
from ..domain.types import Verdict, now
from .metrics import dimension_deltas, significance
from .noise import flaky_case_ids, recent_case_history

SMALL_SUITE_MARGIN_POINTS = 5.0


@dataclass
class VerdictResult:
    verdict: str
    dimensions: dict
    significant: bool
    strikes: int
    alert: bool
    flaky_cases: list[str] = field(default_factory=list)
    worst_dimension: str | None = None
    worst_drop: float = 0.0
    stats: dict[str, Any] = field(default_factory=dict)


class DriftEngine:
    def __init__(self, settings=None):
        self.settings = settings or get_settings()

    async def evaluate(
        self,
        s: AsyncSession,
        run_id: str,
        baseline_id: str,
    ) -> VerdictResult:
        run = await r.get_run(s, run_id)
        baseline = await s.get(r.m.Baseline, baseline_id)
        if not run or not baseline:
            raise KeyError(f"run/baseline missing: {run_id}/{baseline_id}")
        if run.skill_id != baseline.skill_id:
            raise ValueError("run and baseline belong to different skills")

        base_dims = baseline.snapshot.get("dimensions", {})
        cur_dims = (run.stats or {}).get("dimensions", {})
        deltas = dimension_deltas(base_dims, cur_dims)

        # paired outcomes for significance (case-id aligned)
        current_rows = await r.list_case_results(s, run_id)
        current_pass: dict[str, bool] = {row.case_id: bool(row.passed) for row in current_rows}
        history = await recent_case_history(s, run_id, run.skill_id)
        flakes = flaky_case_ids(history, current_pass)
        # pair against baseline run's outcomes
        base_rows = await r.list_case_results(s, baseline.run_id)
        base_pass: dict[str, bool] = {row.case_id: bool(row.passed) for row in base_rows}
        pairs = [
            (base_pass.get(cid, False), current_pass.get(cid, False))
            for cid in current_pass
            if cid in base_pass
        ]
        sig = significance(
            pairs, self.settings.min_cases_for_ztest, self.settings.significance_level
        )

        verdict, worst_dim, worst_drop = self._verdict(
            deltas, bool(sig.get("significant"))
        )

        # two-strike bookkeeping
        prev = await r.latest_drift_eval(s, run.skill_id)
        strikes = 1
        if prev and prev.verdict == verdict and verdict in ("minor", "major"):
            strikes = prev.strikes + 1
        alert = verdict == "major" or (verdict == "minor" and strikes >= 2)

        return VerdictResult(
            verdict=verdict,
            dimensions=deltas,
            significant=bool(sig.get("significant")),
            strikes=strikes,
            alert=alert,
            flaky_cases=sorted(flakes),
            worst_dimension=worst_dim,
            worst_drop=round(worst_drop, 2),
            stats={
                "paired_cases": len(pairs),
                "z": sig.get("z"),
                "p_value": sig.get("p_value"),
                "significance_note": sig.get("note"),
            },
        )

    def _verdict(self, deltas: dict, significant: bool) -> tuple[str, str | None, float]:
        worst_dim, worst_drop = None, 0.0
        for dim, d in deltas.items():
            delta = d.get("delta")
            if delta is None:
                continue
            drop = -delta
            if drop > worst_drop:
                worst_drop, worst_dim = drop, dim
        if worst_dim is None:
            return Verdict.NONE.value, None, 0.0
        # Without statistical significance (small suite or noisy result), a
        # larger raw drop is required before we call it major.
        major_threshold = self.settings.major_drop_points
        if not significant:
            major_threshold += SMALL_SUITE_MARGIN_POINTS
        if worst_drop >= major_threshold:
            return Verdict.MAJOR.value, worst_dim, worst_drop
        if worst_drop >= self.settings.minor_drop_points:
            return Verdict.MINOR.value, worst_dim, worst_drop
        return Verdict.NONE.value, worst_dim, worst_drop


async def eval_drift(
    s: AsyncSession,
    run_id: str,
    baseline_id: str,
    enqueue_report: bool = True,
) -> dict:
    """Full M5 pipeline: engine verdict -> persist drift_eval -> fan out
    report job + alert event. Used by the worker and API."""
    engine = DriftEngine()
    result = await engine.evaluate(s, run_id, baseline_id)
    run = await r.get_run(s, run_id)
    drift = await r.create_drift_eval(
        s,
        org_id=run.org_id,
        skill_id=run.skill_id,
        run_id=run_id,
        baseline_id=baseline_id,
        verdict=result.verdict,
        dimensions={
            "deltas": result.dimensions,
            "worst": {
                "dimension": result.worst_dimension,
                "drop_points": result.worst_drop,
            },
            "stats": result.stats,
            "flaky_cases": result.flaky_cases,
        },
        strikes=result.strikes,
        significant=result.significant,
    )
    if enqueue_report:
        await r.enqueue_job(
            s, "report_gen", {"run_id": run_id, "drift_eval_id": drift.id},
            dedupe_key=f"report:{run_id}",
        )
    if result.alert:
        await r.create_event(
            s,
            run.org_id,
            "drift.alert",
            {
                "skill_id": run.skill_id,
                "run_id": run_id,
                "drift_eval_id": drift.id,
                "verdict": result.verdict,
                "strikes": result.strikes,
                "worst_dimension": result.worst_dimension,
                "drop_points": result.worst_drop,
                "flaky_cases": result.flaky_cases,
            },
        )
    return {
        "drift_eval_id": drift.id,
        "verdict": result.verdict,
        "strikes": result.strikes,
        "alert": result.alert,
        "worst_dimension": result.worst_dimension,
        "drop_points": result.worst_drop,
        "significant": result.significant,
        "flaky_cases": result.flaky_cases,
        "evaluated_at": now(),
    }
