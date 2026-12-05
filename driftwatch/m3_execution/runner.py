"""Run orchestrator (M3): execute a Run end-to-end against the evaluator.

Status machine: queued -> running -> succeeded | failed.
- baseline runs create the Baseline snapshot (the drift engine's reference)
- non-baseline runs hand off to the drift engine via a follow-up job
- BYOK: the org's model key is decrypted from the vault only inside this call
  and never leaves the worker process.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import repo as r
from ..domain.types import now
from .evaluator import BuiltInEvaluator, RunOutcome
from .model_client import ModelError
from .ports import ModelClientPort, VaultPort


class RunExecutionError(RuntimeError):
    pass


async def resolve_model_key(
    s: AsyncSession, org_id: str, provider: str, vault: VaultPort
) -> str:
    """Fetch the org's BYOK key for a provider (decrypted), or '' when absent
    (BYOK-optional setups; e.g. mock backend)."""
    row = await r.get_model_key(s, org_id, provider)
    if not row:
        return ""
    try:
        return vault.decrypt(row.ciphertext)
    except Exception as e:  # VaultError
        raise RunExecutionError(f"model key undecryptable for {provider}: {e}") from e


class RunOrchestrator:
    """Owns one run execution. One instance per run; safe to run in a task."""

    def __init__(
        self,
        evaluator: BuiltInEvaluator | None = None,
    ):
        self.evaluator = evaluator or BuiltInEvaluator()
        self.settings = get_settings()

    async def execute(
        self,
        s: AsyncSession,
        run_id: str,
        client: ModelClientPort,
        vault: VaultPort,
    ) -> dict:
        run = await r.get_run(s, run_id)
        if not run:
            raise RunExecutionError(f"run not found: {run_id}")
        if run.status == "succeeded":
            # idempotent retry (e.g. worker redelivery after a commit race):
            # return the stored outcome instead of double-executing
            return {
                "run_id": run_id,
                "status": "succeeded",
                "dimensions": (run.stats or {}).get("dimensions", {}),
                "next": "already_succeeded",
            }
        if run.status == "failed":
            # queue-level retry of a failed run: reset and re-execute cleanly
            # (case results are cleared so the re-run writes a complete set)
            await r.clear_case_results(s, run_id)
            await r.update_run(s, run_id, status="queued", error=None)
            run = await r.get_run(s, run_id)
        if run.status != "queued":
            raise RunExecutionError(f"run {run_id} is {run.status}, expected queued")

        suite = await r.get_suite(s, run.suite_id)
        skill = await r.get_skill(s, run.skill_id)
        if not suite or not skill:
            raise RunExecutionError("suite or skill missing for run")

        settings = self.settings
        started = now()
        await r.update_run(s, run_id, status="running", started_at=started)

        try:
            instructions = _instructions_from_manifest(skill.manifest_yaml)
            api_key = await resolve_model_key(s, run.org_id, settings.default_provider, vault)
            outcome: RunOutcome = await self.evaluator.evaluate(
                skill_name=skill.name,
                skill_instructions=instructions,
                cases=suite.cases,
                model=run.model_id or settings.default_model_id,
                client=client,
                api_key=api_key,
                concurrency=settings.run_concurrency,
            )
        except (ModelError, RunExecutionError) as e:
            failed_at = now()
            await r.update_run(
                s, run_id, status="failed", finished_at=failed_at, error=str(e)[:4000]
            )
            return {"run_id": run_id, "status": "failed", "error": str(e)[:1000]}

        finished = now()
        for case in outcome.cases:
            await r.add_case_result(s, run_id, case)
        await r.update_run(
            s,
            run_id,
            status="succeeded",
            finished_at=finished,
            stats={
                **outcome.stats,
                "dimensions": outcome.dimensions,
            },
        )

        if run.kind == "baseline":
            baseline = await r.create_baseline(
                s,
                org_id=run.org_id,
                skill_id=run.skill_id,
                suite_id=run.suite_id,
                run_id=run_id,
                model_id=run.model_id or settings.default_model_id,
                snapshot={"dimensions": outcome.dimensions, "stats": outcome.stats},
            )
            await r.create_event(
                s,
                run.org_id,
                "baseline.captured",
                {
                    "skill_id": run.skill_id,
                    "run_id": run_id,
                    "baseline_id": baseline.id,
                    "dimensions": outcome.dimensions,
                },
            )
            next_job = None  # baselines are the reference, nothing to diff
        else:
            baseline = await r.latest_baseline(s, run.skill_id)
            if baseline:
                await r.enqueue_job(
                    s,
                    "drift_eval",
                    {"run_id": run_id, "baseline_id": baseline.id},
                    dedupe_key=f"drift:{run_id}",
                )
            next_job = "drift_eval" if baseline else None

        return {
            "run_id": run_id,
            "status": "succeeded",
            "dimensions": outcome.dimensions,
            "next": next_job,
        }


def _instructions_from_manifest(manifest_yaml: str) -> str:
    """The injected skill content is the FULL SKILL.md (frontmatter + body) -
    how real harnesses load skills; the evaluator's scoring and the mock
    model's skill-following behavior both key off this content."""
    return manifest_yaml


async def execute_run(
    s: AsyncSession,
    run_id: str,
    client: ModelClientPort,
    vault: VaultPort,
    evaluator: BuiltInEvaluator | None = None,
) -> dict:
    """Module-level convenience used by the worker and CLI."""
    return await RunOrchestrator(evaluator).execute(s, run_id, client, vault)
