"""End-to-end demo (Phase 0 lead-magnet shape, CLI-reproducible).

Runs the whole pipeline against a throwaway database, a fake GitHub repo and
the deterministic mock model, simulating a real drift event through the REAL
module paths (no shortcuts):

  1. create the demo org
  2. ingest a 2-skill repo (AAIF SKILL.md + evals/evals.json layout)
  3. draft + approve suites, run baselines on the good model
  4. simulate a provider release through the real M4 pipeline (fan-out)
  5. drain the queue with the real worker loop, with the new model
     configured degraded (DW_MOCK_DEGRADED_MODELS) - runs execute, drift
     verdicts fire, reports are signed, events land in the outbox
  6. print verdicts, one report and the fleet matrix
"""

from __future__ import annotations

import json
import os

from .config import get_settings, reset_settings
from .db import Database, migrate
from .db import repo as r
from .domain.types import now
from .log import configure_logging
from .m1_adapters.ingester import RepoSnapshot, ingest_repo
from .m2_suite.approval import approve_suite, create_draft
from .m3_execution.model_client import make_model_client
from .m3_execution.runner import execute_run
from .m3_execution.vault import make_vault
from .m4_watch.detector import process_releases
from .m4_watch.feeds import Release
from .worker.service import tick_once

DEMO_ORG = "demo"
GOOD_MODEL = "claude-4-6"
DRIFTED_MODEL = "claude-4-7"


def demo_repo() -> RepoSnapshot:
    return RepoSnapshot(
        ref="acme/agent-skills@main",
        files={
            **RepoSnapshot.build_skill(
                name="monthly-close",
                description="Runs the accounting monthly close checklist "
                "with reconciliation and journal entries.",
                body=(
                    "## Usage\n"
                    "1. Pull trial balance from the ledger\n"
                    "2. Reconcile every suspense account\n"
                    "3. Post adjusting journal entries\n"
                    "4. Generate the close report\n"
                ),
            ),
            **RepoSnapshot.build_skill(
                name="eu-ai-act-registry",
                description="Maintains the EU AI Act conformity registry with "
                "risk classification and logging evidence.",
                body=(
                    "## Usage\n"
                    "1. Classify each system by risk tier\n"
                    "2. Record technical documentation links\n"
                    "3. Attach logging evidence\n"
                    "4. Export the registry for auditors\n"
                ),
            ),
        },
    )


async def run_demo(database_url: str | None = None, quiet: bool = False) -> dict:
    """Full demo run on a THROWAWABLE database (repeatable by design).

    Returns a summary dict (used by tests and the CLI)."""
    import tempfile

    reset_settings()
    get_settings()
    configure_logging("WARNING")
    url = database_url or (
        "sqlite+aiosqlite:///" + tempfile.mktemp(prefix="driftwatch-demo-", suffix=".db")
    )
    db = Database.create(url)
    await migrate(db.engine)

    def say(step: str, msg: str) -> None:
        if not quiet:
            print(f"[{step}] {msg}")

    # 1. org
    async with db.session() as s:
        org = await r.get_org_by_slug(s, DEMO_ORG) or await r.create_org(
            s, "Demo Org", DEMO_ORG, plan="team"
        )
        await s.commit()
        org_id = org.id

    # 2. ingest
    snapshot = demo_repo()
    async with db.session() as s:
        report = await ingest_repo(s, org_id, snapshot.ref, snapshot.as_fake_client())
        await s.commit()
    say(1, f"ingested {len(report.upserted)} skills: {', '.join(report.upserted)}")

    # 3. draft + approve + baseline on the good model
    client = make_model_client()
    vault = make_vault()
    async with db.session() as s:
        skills, _ = await r.list_skills(s, org_id, active=True, limit=100)
        for skill in skills:
            draft = await create_draft(s, org_id, skill.id)
            result = await approve_suite(s, org_id, draft.id, "demo")
            await s.commit()
            outcome = await execute_run(s, result["run"].id, client, vault)
            await s.commit()
            dims = outcome.get("dimensions", {})
            say(2, f"{skill.name}: baseline {json.dumps(dims)}")

    # 4. release through the real M4 pipeline (fan-out to queue)
    async with db.session() as s:
        release = Release(
            provider="anthropic", model_id=DRIFTED_MODEL,
            version="2026-12-05", released_at=now(),
            notes={"change": "new default model"},
        )
        summary = await process_releases(s, [release])
        await s.commit()
    say(3, f"release {DRIFTED_MODEL}: {json.dumps(summary)}")

    # 5. worker drains the queue; the drifted model is degraded via settings
    reset_settings()
    os.environ["DW_MOCK_DEGRADED_MODELS"] = DRIFTED_MODEL
    try:
        reset_settings()
        ticks = 0
        while True:
            async with db.session() as s:
                depth = await r.queue_depth(s)
            if depth == 0 or ticks > 300:
                break
            job = await tick_once(db, "demo-worker")
            ticks += 1
            if job:
                say(4, f"job {job['type']}: {job['status']}")
    finally:
        os.environ.pop("DW_MOCK_DEGRADED_MODELS", None)
        reset_settings()

    # 6. results
    results: dict = {"skills": {}, "ok": True}
    from .m6_reporting.render import render_markdown
    from .m6_reporting.reports import compatibility_matrix

    async with db.session() as s:
        drifts, _ = await r.list_drift_evals(s, org_id, limit=50)
        for d in drifts:
            skill = await r.get_skill(s, d.skill_id)
            results["skills"][skill.name if skill else d.skill_id] = {
                "verdict": d.verdict, "significant": d.significant,
                "strikes": d.strikes,
            }
            say(5, f"{skill.name if skill else d.skill_id}: drift "
                   f"{d.verdict.upper()} (strikes {d.strikes})")
        matrix = await compatibility_matrix(s, org_id)
        results["matrix"] = matrix
        sample_report = None
        if drifts:
            sample_report = await r.latest_report_for_skill(s, drifts[0].skill_id)
        if sample_report:
            if not quiet:
                print(render_markdown(sample_report.payload))
            results["sample_report_id"] = sample_report.id
            results["sample_badge"] = sample_report.badge_state
    await db.dispose()
    return results
