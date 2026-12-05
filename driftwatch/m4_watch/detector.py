"""Release processing (M4): dedupe, trigger creation, SLA fan-out.

For each NEW release (deduped on provider+model+version) and each org:
1. create a trigger with ``sla_due_at`` = released_at + SLA hours
2. fan out one ``run_suite`` job per ACTIVE skill with an approved suite,
   tagged kind=update, model=release model, linked to the release row
3. mark the trigger fired and emit a ``model_update.detected`` event

Idempotency: re-processing the same releases is a no-op (release unique key
+ trigger unique key + job dedupe keys).
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import repo as r
from ..domain.types import now, sla_due
from .feeds import Release


async def process_releases(
    s: AsyncSession,
    releases: list[Release],
    sla_hours: float | None = None,
) -> dict:
    """Ingest releases and fan out update re-runs. Returns a summary."""
    settings = get_settings()
    sla_h = sla_hours if sla_hours is not None else settings.default_sla_hours
    summary = {
        "polled": len(releases),
        "new_releases": 0,
        "triggers": 0,
        "jobs": 0,
        "orgs": 0,
    }
    for rel in releases:
        release_row, created = await r.upsert_release(
            s,
            provider=rel.provider,
            model_id=rel.model_id,
            version=rel.version,
            released_at=rel.released_at,
            notes=rel.notes,
        )
        if not created:
            continue
        summary["new_releases"] += 1
        orgs = await r.list_org_ids(s)
        for org_id in orgs:
            summary["orgs"] += 1
            trigger = await r.create_trigger(
                s, org_id, release_row.id, sla_due(rel.released_at, sla_h)
            )
            if trigger:
                summary["triggers"] += 1
            skills, _ = await r.list_skills(s, org_id, active=True, limit=1000)
            for skill in skills:
                suite = await r.latest_suite(s, skill.id, status="approved")
                if not suite:
                    continue
                run = await r.create_run(
                    s,
                    org_id=org_id,
                    skill_id=skill.id,
                    suite_id=suite.id,
                    kind="update",
                    trigger="model_update",
                    model_id=rel.model_id,
                    model_release_id=release_row.id,
                )
                await r.enqueue_job(
                    s,
                    "run_suite",
                    {"run_id": run.id, "org_id": org_id},
                    dedupe_key=f"run:{run.id}",
                )
                summary["jobs"] += 1
            if trigger:
                await r.mark_trigger_fired(s, trigger.id)
                await r.create_event(
                    s,
                    org_id,
                    "model_update.detected",
                    {
                        "provider": rel.provider,
                        "model_id": rel.model_id,
                        "version": rel.version,
                        "released_at": rel.released_at,
                        "sla_due_at": sla_due(rel.released_at, sla_h),
                    },
                )
    return summary


async def monitor_sla(s: AsyncSession, when: float | None = None) -> list[dict]:
    """Mark breached triggers (SLA window closed, no successful re-runs) and
    emit breach events. Returns the breach list for ops/alerting."""
    when = when if when is not None else now()
    breached_ids = await r.mark_triggers_breached(s, when)
    breaches: list[dict] = []
    for tid in breached_ids:
        trig = await s.get(r.m.Trigger, tid)
        if not trig:
            continue
        release = await s.get(r.m.ModelRelease, trig.model_release_id)
        breach = {
            "trigger_id": tid,
            "org_id": trig.org_id,
            "provider": release.provider if release else "",
            "model_id": release.model_id if release else "",
            "version": release.version if release else "",
            "sla_due_at": trig.sla_due_at,
        }
        breaches.append(breach)
        await r.create_event(s, trig.org_id, "sla.breached", breach)
    return breaches
