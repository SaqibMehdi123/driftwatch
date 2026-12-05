"""Job handlers (worker).

Each handler receives (session, job) and owns its transaction slice. New
job types register in HANDLERS. Handlers must be idempotent: the queue
guarantees at-least-once delivery.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import repo as r
from ..domain.types import now
from ..log import bind_logger
from ..m3_execution.model_client import make_model_client
from ..m3_execution.runner import execute_run
from ..m3_execution.vault import make_vault
from ..m4_watch.watcher import watch_once
from ..m5_drift.engine import eval_drift
from ..m6_reporting.reports import build_drift_report, verdict_to_badge
from ..m7_control.events import drain_outbox

log = bind_logger(__name__, module="worker")


async def handle_run_suite(s: AsyncSession, job) -> dict:
    """Execute a queued run (baseline / update / canary / pr_check)."""
    run_id = job.payload["run_id"]
    client = make_model_client()
    vault = make_vault()
    return await execute_run(s, run_id, client, vault)


async def handle_drift_eval(s: AsyncSession, job) -> dict:
    """Compare a finished run against its baseline; fans out reporting."""
    return await eval_drift(s, job.payload["run_id"], job.payload["baseline_id"])


async def handle_report_gen(s: AsyncSession, job) -> dict:
    """Build + sign the drift report, store it with its badge state."""
    from ..db.models import DriftEval, Run

    run_id = job.payload["run_id"]
    drift_id = job.payload["drift_eval_id"]
    drift = await s.get(DriftEval, drift_id)
    if not drift:
        raise KeyError(f"drift eval missing: {drift_id}")
    secret = get_settings().secret_key.get_secret_value()
    payload = await build_drift_report(s, run_id, drift_id, secret)
    badge = verdict_to_badge(drift.verdict)
    report = await r.create_report(
        s,
        org_id=drift.org_id,
        skill_id=drift.skill_id,
        run_id=run_id,
        kind="drift",
        payload=payload,
        badge_state=badge,
        signature=payload["signature"],
    )
    await r.create_event(
        s, drift.org_id, "report.created",
        {"report_id": report.id, "badge": badge, "run_id": run_id,
         "verdict": drift.verdict},
    )
    # keep a typed reference for lint clarity
    _ = (Run, run_id)
    return {"report_id": report.id, "badge": badge}


async def handle_watch_feeds(s: AsyncSession, job) -> dict:
    """One M4 watch cycle: poll feed, fan out updates, monitor SLA."""
    return await watch_once(s)


async def handle_canary_scan(s: AsyncSession, job) -> dict:
    """Weekly canary: sample ``canary_fraction`` of each org's active skills."""
    settings = get_settings()
    orgs = await r.list_org_ids(s)
    enqueued = 0
    for org_id in orgs:
        skills, total = await r.list_skills(s, org_id, active=True, limit=1000)
        if not skills:
            continue
        take = max(1, int(total * settings.canary_fraction))
        for skill in skills[:take]:
            suite = await r.latest_suite(s, skill.id, status="approved")
            if not suite:
                continue
            run = await r.create_run(
                s, org_id, skill.id, suite.id, kind="canary", trigger="schedule"
            )
            await r.enqueue_job(
                s, "run_suite", {"run_id": run.id, "org_id": org_id},
                dedupe_key=f"run:{run.id}",
            )
            enqueued += 1
    return {"enqueued": enqueued}


async def handle_deliver_events(s: AsyncSession, job) -> dict:
    """Outbox drain: deliver pending events to webhooks/Slack."""
    delivered = await drain_outbox(s)
    return {"delivered": delivered}


async def handle_maintenance(s: AsyncSession, job) -> dict:
    """Periodic maintenance: rate-limit window cleanup + stale claim requeue."""
    cleaned = await r.cleanup_rate_limits(s, now())
    requeued = await r.requeue_stale_claims(s, older_than_s=300.0, when=now())
    # reschedule maintenance hourly
    await r.enqueue_job(
        s, "maintenance", {}, run_at=now() + 3600.0,
        dedupe_key=f"maint:{int(now() // 3600) + 1}",
    )
    return {"cleaned": cleaned, "requeued": requeued}


HANDLERS: dict[
    str, Callable[[AsyncSession, object], Awaitable[dict]]
] = {
    "run_suite": handle_run_suite,
    "drift_eval": handle_drift_eval,
    "report_gen": handle_report_gen,
    "watch_feeds": handle_watch_feeds,
    "canary_scan": handle_canary_scan,
    "deliver_events": handle_deliver_events,
    "maintenance": handle_maintenance,
}


def startup_jobs() -> list[tuple[str, dict, float | None]]:
    """Jobs the worker ensures exist on boot (self-scheduling cycles)."""
    settings = get_settings()
    window = int(now() // settings.feed_interval_s) + 1
    return [
        ("watch_feeds", {}, window * settings.feed_interval_s),
        ("maintenance", {}, now() + 60.0),
    ]


async def ensure_startup_jobs(s: AsyncSession) -> None:
    """Ensure the self-scheduling cycles exist (idempotent via dedupe keys)."""
    settings = get_settings()
    for type_, payload, run_at in startup_jobs():
        interval = max(settings.feed_interval_s, 1.0)
        await r.enqueue_job(
            s, type_, payload, run_at=run_at,
            dedupe_key=f"{type_}:{int((run_at or now()) // interval)}",
        )
