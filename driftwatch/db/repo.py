"""Async repositories: the ONLY place raw SQL/ORM queries live.

Functions take an ``AsyncSession``; callers own transaction boundaries.
Multi-tenant by org_id everywhere - this is the tenant-isolation boundary.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..domain.types import now as ts_now
from . import models as m

# ---------------------------------------------------------------- orgs/tokens


async def create_org(s: AsyncSession, name: str, slug: str, plan: str = "free") -> m.Org:
    org = m.Org(id=_id(), name=name, slug=slug, plan=plan, created_at=ts_now())
    s.add(org)
    await s.flush()
    return org


async def get_org(s: AsyncSession, org_id: str) -> m.Org | None:
    return await s.get(m.Org, org_id)


async def get_org_by_slug(s: AsyncSession, slug: str) -> m.Org | None:
    return (await s.execute(select(m.Org).where(m.Org.slug == slug))).scalar_one_or_none()


async def list_org_ids(s: AsyncSession) -> list[str]:
    return (await s.execute(select(m.Org.id))).scalars().all()


async def create_token(
    s: AsyncSession, org_id: str, token_hash: str, name: str = "default",
    scopes: str = "read,write", user_id: str | None = None,
) -> m.ApiToken:
    tok = m.ApiToken(
        id=_id(), org_id=org_id, token_hash=token_hash, name=name,
        scopes=scopes, user_id=user_id, created_at=ts_now(),
    )
    s.add(tok)
    await s.flush()
    return tok


async def get_token_by_hash(s: AsyncSession, token_hash: str) -> m.ApiToken | None:
    return (
        await s.execute(select(m.ApiToken).where(m.ApiToken.token_hash == token_hash))
    ).scalar_one_or_none()


async def touch_token(s: AsyncSession, token_id: str, when: float) -> None:
    await s.execute(
        update(m.ApiToken).where(m.ApiToken.id == token_id).values(last_used_at=when)
    )


async def list_tokens(s: AsyncSession, org_id: str) -> list[m.ApiToken]:
    return (
        (
            await s.execute(
                select(m.ApiToken)
                .where(m.ApiToken.org_id == org_id, m.ApiToken.revoked.is_(False))
                .order_by(m.ApiToken.created_at)
            )
        )
        .scalars()
        .all()
    )


async def revoke_token(s: AsyncSession, org_id: str, token_id: str) -> bool:
    res = await s.execute(
        update(m.ApiToken)
        .where(m.ApiToken.id == token_id, m.ApiToken.org_id == org_id)
        .values(revoked=True)
    )
    return res.rowcount > 0


# ---------------------------------------------------------------- users


async def create_user(
    s: AsyncSession, email: str, password_hash: str, org_id: str, name: str = "",
) -> m.User:
    user = m.User(
        id=_id(), email=email.lower(), name=name, password_hash=password_hash,
        org_id=org_id, created_at=ts_now(),
    )
    s.add(user)
    await s.flush()
    return user


async def get_user_by_email(s: AsyncSession, email: str) -> m.User | None:
    return (
        await s.execute(select(m.User).where(m.User.email == email.lower()))
    ).scalar_one_or_none()


async def get_user(s: AsyncSession, user_id: str) -> m.User | None:
    return await s.get(m.User, user_id)


async def touch_user_login(s: AsyncSession, user_id: str, when: float) -> None:
    await s.execute(
        update(m.User).where(m.User.id == user_id).values(last_login_at=when)
    )


async def unique_org_slug(s: AsyncSession, base: str) -> str:
    """Return ``base`` (normalized) or base-2, base-3... - free, unique."""
    slug = "".join(c if c.isalnum() else "-" for c in base.lower()).strip("-")
    slug = "-".join(p for p in slug.split("-") if p) or "org"
    candidate, n = slug, 1
    while await get_org_by_slug(s, candidate):
        n += 1
        candidate = f"{slug}-{n}"
    return candidate


# ---------------------------------------------------------------- skills


async def upsert_skill(
    s: AsyncSession,
    org_id: str,
    source_ref: str,
    path: str,
    name: str,
    manifest_yaml: str,
    meta: dict,
    source_type: str = "github",
) -> m.Skill:
    """Insert or refresh a skill; stable identity per (org, source_ref, path)."""
    existing = (
        await s.execute(
            select(m.Skill).where(
                m.Skill.org_id == org_id,
                m.Skill.source_ref == source_ref,
                m.Skill.path == path,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.name = name
        existing.manifest_yaml = manifest_yaml
        existing.meta_json = meta
        existing.updated_at = ts_now()
        await s.flush()
        return existing
    skill = m.Skill(
        id=_id(), org_id=org_id, source_type=source_type, source_ref=source_ref,
        path=path, name=name, manifest_yaml=manifest_yaml, meta_json=meta,
        active=True, created_at=ts_now(), updated_at=ts_now(),
    )
    s.add(skill)
    await s.flush()
    return skill


async def get_skill(
    s: AsyncSession, skill_id: str, org_id: str | None = None
) -> m.Skill | None:
    """Fetch a skill; org_id is the tenant filter when given (API layer
    always passes it; internal module calls may omit it when the parent row
    is already org-scoped, e.g. via a run)."""
    q = select(m.Skill).where(m.Skill.id == skill_id)
    if org_id:
        q = q.where(m.Skill.org_id == org_id)
    return (await s.execute(q)).scalar_one_or_none()


async def list_skills(
    s: AsyncSession, org_id: str, active: bool | None = None,
    offset: int = 0, limit: int = 50,
) -> tuple[list[m.Skill], int]:
    q = select(m.Skill).where(m.Skill.org_id == org_id)
    cq = select(func.count()).select_from(m.Skill).where(m.Skill.org_id == org_id)
    if active is not None:
        q = q.where(m.Skill.active.is_(active))
        cq = cq.where(m.Skill.active.is_(active))
    total = (await s.execute(cq)).scalar_one()
    rows = (
        (
            await s.execute(
                q.order_by(m.Skill.created_at, m.Skill.id).offset(offset).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return rows, total


async def set_skill_active(
    s: AsyncSession, org_id: str, skill_id: str, active: bool
) -> bool:
    res = await s.execute(
        update(m.Skill)
        .where(m.Skill.id == skill_id, m.Skill.org_id == org_id)
        .values(active=active, updated_at=ts_now())
    )
    return res.rowcount > 0


# ---------------------------------------------------------------- suites


async def create_suite(
    s: AsyncSession, org_id: str, skill_id: str, cases: list[dict]
) -> m.Suite:
    latest = (
        await s.execute(
            select(func.max(m.Suite.version)).where(m.Suite.skill_id == skill_id)
        )
    ).scalar_one()
    suite = m.Suite(
        id=_id(), org_id=org_id, skill_id=skill_id, version=(latest or 0) + 1,
        cases=cases, status="draft", created_at=ts_now(),
    )
    s.add(suite)
    await s.flush()
    return suite


async def get_suite(s: AsyncSession, suite_id: str, org_id: str | None = None) -> m.Suite | None:
    q = select(m.Suite).where(m.Suite.id == suite_id)
    if org_id:
        q = q.where(m.Suite.org_id == org_id)
    return (await s.execute(q)).scalar_one_or_none()


async def list_suites(
    s: AsyncSession, org_id: str, skill_id: str,
) -> list[m.Suite]:
    """All suites of one skill, newest version first (org-scoped)."""
    q = (
        select(m.Suite)
        .where(m.Suite.org_id == org_id, m.Suite.skill_id == skill_id)
        .order_by(m.Suite.version.desc())
    )
    return list((await s.execute(q)).scalars().all())


async def latest_suite(
    s: AsyncSession, skill_id: str, status: str | None = "approved"
) -> m.Suite | None:
    q = select(m.Suite).where(m.Suite.skill_id == skill_id)
    if status:
        q = q.where(m.Suite.status == status)
    q = q.order_by(m.Suite.version.desc()).limit(1)
    return (await s.execute(q)).scalar_one_or_none()


async def set_suite_status(
    s: AsyncSession, suite_id: str, status: str, approved_by: str | None = None
) -> m.Suite | None:
    values: dict = {"status": status}
    if status == "approved":
        values["approved_at"] = ts_now()
        values["approved_by"] = approved_by
    await s.execute(
        update(m.Suite).where(m.Suite.id == suite_id).values(**values)
    )
    return await get_suite(s, suite_id)


async def retire_other_suites(s: AsyncSession, skill_id: str, keep_id: str) -> None:
    await s.execute(
        update(m.Suite)
        .where(m.Suite.skill_id == skill_id, m.Suite.id != keep_id, m.Suite.status == "approved")
        .values(status="retired")
    )


# ---------------------------------------------------------------- baselines


async def create_baseline(
    s: AsyncSession, org_id: str, skill_id: str, suite_id: str, run_id: str,
    model_id: str, snapshot: dict,
) -> m.Baseline:
    b = m.Baseline(
        id=_id(), org_id=org_id, skill_id=skill_id, suite_id=suite_id, run_id=run_id,
        model_id=model_id, snapshot=snapshot, created_at=ts_now(),
    )
    s.add(b)
    await s.flush()
    return b


async def latest_baseline(s: AsyncSession, skill_id: str) -> m.Baseline | None:
    return (
        await s.execute(
            select(m.Baseline)
            .where(m.Baseline.skill_id == skill_id)
            .order_by(m.Baseline.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


# ---------------------------------------------------------------- runs


async def create_run(
    s: AsyncSession, org_id: str, skill_id: str, suite_id: str, kind: str,
    trigger: str = "manual", model_id: str = "", model_release_id: str | None = None,
) -> m.Run:
    run = m.Run(
        id=_id(), org_id=org_id, skill_id=skill_id, suite_id=suite_id, kind=kind,
        status="queued", trigger=trigger, model_id=model_id,
        model_release_id=model_release_id, created_at=ts_now(),
    )
    s.add(run)
    await s.flush()
    return run


async def get_run(s: AsyncSession, run_id: str, org_id: str | None = None) -> m.Run | None:
    q = select(m.Run).where(m.Run.id == run_id)
    if org_id:
        q = q.where(m.Run.org_id == org_id)
    return (await s.execute(q)).scalar_one_or_none()


async def update_run(
    s: AsyncSession, run_id: str, **values
) -> None:
    await s.execute(update(m.Run).where(m.Run.id == run_id).values(**values))


async def list_runs(
    s: AsyncSession, org_id: str, skill_id: str | None = None,
    kind: str | None = None, status: str | None = None,
    offset: int = 0, limit: int = 50,
) -> tuple[list[m.Run], int]:
    q = select(m.Run).where(m.Run.org_id == org_id)
    cq = select(func.count()).select_from(m.Run).where(m.Run.org_id == org_id)
    if skill_id:
        q = q.where(m.Run.skill_id == skill_id)
        cq = cq.where(m.Run.skill_id == skill_id)
    if kind:
        q = q.where(m.Run.kind == kind)
        cq = cq.where(m.Run.kind == kind)
    if status:
        q = q.where(m.Run.status == status)
        cq = cq.where(m.Run.status == status)
    total = (await s.execute(cq)).scalar_one()
    rows = (
        (
            await s.execute(
                q.order_by(m.Run.created_at.desc(), m.Run.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return rows, total


async def add_case_result(
    s: AsyncSession, run_id: str, case: dict
) -> m.RunCaseResult:
    row = m.RunCaseResult(
        id=f"{run_id}:{case['case_id']}", run_id=run_id, case_id=case["case_id"],
        passed=case.get("passed", False),
        passed_without_skill=case.get("passed_without_skill"),
        scores=case.get("scores", {}), output_excerpt=case.get("output_excerpt", ""),
        duration_ms=case.get("duration_ms", 0),
    )
    s.add(row)
    await s.flush()
    return row


async def list_recent_run_ids(
    s: AsyncSession, skill_id: str, before_ts: float, limit: int = 3,
    exclude_baseline: bool = True,
) -> list[str]:
    """Ids of the most recent SUCCEEDED non-baseline runs before ``before_ts``."""
    q = select(m.Run.id).where(
        m.Run.skill_id == skill_id,
        m.Run.status == "succeeded",
        m.Run.created_at < before_ts,
    )
    if exclude_baseline:
        q = q.where(m.Run.kind != "baseline")
    rows = (
        await s.execute(q.order_by(m.Run.created_at.desc()).limit(limit))
    ).scalars().all()
    return list(rows)


async def list_case_results(s: AsyncSession, run_id: str) -> list[m.RunCaseResult]:
    return (
        (await s.execute(select(m.RunCaseResult).where(m.RunCaseResult.run_id == run_id)))
        .scalars()
        .all()
    )


async def clear_case_results(s: AsyncSession, run_id: str) -> None:
    """Remove partial case results before a clean re-run (retry semantics)."""
    await s.execute(delete(m.RunCaseResult).where(m.RunCaseResult.run_id == run_id))


# ---------------------------------------------------------------- releases / triggers


async def upsert_release(
    s: AsyncSession, provider: str, model_id: str, version: str,
    released_at: float, notes: dict | None = None,
) -> tuple[m.ModelRelease, bool]:
    """Returns (release, created?). Deduped on (provider, model_id, version)."""
    existing = (
        await s.execute(
            select(m.ModelRelease).where(
                m.ModelRelease.provider == provider,
                m.ModelRelease.model_id == model_id,
                m.ModelRelease.version == version,
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing, False
    rel = m.ModelRelease(
        id=_id(), provider=provider, model_id=model_id, version=version,
        notes=notes or {}, released_at=released_at,
    )
    s.add(rel)
    try:
        async with s.begin_nested():  # savepoint: don't roll back caller work
            await s.flush()
    except IntegrityError:
        return await upsert_release(s, provider, model_id, version, released_at, notes)
    return rel, True


async def list_releases(s: AsyncSession, limit: int = 50) -> list[m.ModelRelease]:
    return (
        (
            await s.execute(
                select(m.ModelRelease).order_by(m.ModelRelease.released_at.desc()).limit(limit)
            )
        )
        .scalars()
        .all()
    )


async def create_trigger(
    s: AsyncSession, org_id: str, model_release_id: str, sla_due_at: float
) -> m.Trigger | None:
    """Create pending trigger; returns None if already exists (idempotent)."""
    dup = (
        await s.execute(
            select(m.Trigger).where(
                m.Trigger.org_id == org_id, m.Trigger.model_release_id == model_release_id
            )
        )
    ).scalar_one_or_none()
    if dup:
        return None
    t = m.Trigger(
        id=_id(), org_id=org_id, model_release_id=model_release_id,
        sla_due_at=sla_due_at, status="pending", created_at=ts_now(),
    )
    s.add(t)
    await s.flush()
    return t


async def list_triggers(
    s: AsyncSession, org_id: str, status: str | None = None, limit: int = 50
) -> list[m.Trigger]:
    q = select(m.Trigger).where(m.Trigger.org_id == org_id)
    if status:
        q = q.where(m.Trigger.status == status)
    return (
        (await s.execute(q.order_by(m.Trigger.created_at.desc()).limit(limit)))
        .scalars()
        .all()
    )


async def mark_trigger_fired(s: AsyncSession, trigger_id: str) -> None:
    await s.execute(
        update(m.Trigger)
        .where(m.Trigger.id == trigger_id)
        .values(status="fired", fired_at=ts_now())
    )


async def mark_triggers_breached(s: AsyncSession, when: float) -> list[str]:
    """SLA monitor: a fired trigger whose SLA window has closed with zero
    successful re-runs for its org+release is marked breached."""
    rows = (
        (
            await s.execute(
                select(m.Trigger).where(
                    m.Trigger.status == "fired", m.Trigger.sla_due_at < when
                )
            )
        )
        .scalars()
        .all()
    )
    breached: list[str] = []
    for t in rows:
        ok = (
            await s.execute(
                select(func.count())
                .select_from(m.Run)
                .where(
                    m.Run.org_id == t.org_id,
                    m.Run.model_release_id == t.model_release_id,
                    m.Run.status == "succeeded",
                )
            )
        ).scalar_one()
        if ok == 0:
            breached.append(t.id)
    if breached:
        await s.execute(
            update(m.Trigger).where(m.Trigger.id.in_(breached)).values(status="breached")
        )
    return breached


# ---------------------------------------------------------------- drift


async def create_drift_eval(
    s: AsyncSession, org_id: str, skill_id: str, run_id: str, baseline_id: str,
    verdict: str, dimensions: dict, strikes: int, significant: bool,
) -> m.DriftEval:
    d = m.DriftEval(
        id=_id(), org_id=org_id, skill_id=skill_id, run_id=run_id,
        baseline_id=baseline_id, verdict=verdict, dimensions=dimensions,
        strikes=strikes, significant=significant, created_at=ts_now(),
    )
    s.add(d)
    await s.flush()
    return d


async def latest_drift_eval(s: AsyncSession, skill_id: str) -> m.DriftEval | None:
    return (
        await s.execute(
            select(m.DriftEval)
            .where(m.DriftEval.skill_id == skill_id)
            .order_by(m.DriftEval.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def list_drift_evals(
    s: AsyncSession, org_id: str, skill_id: str | None = None,
    verdict: str | None = None, offset: int = 0, limit: int = 50,
) -> tuple[list[m.DriftEval], int]:
    q = select(m.DriftEval).where(m.DriftEval.org_id == org_id)
    cq = select(func.count()).select_from(m.DriftEval).where(m.DriftEval.org_id == org_id)
    if skill_id:
        q = q.where(m.DriftEval.skill_id == skill_id)
        cq = cq.where(m.DriftEval.skill_id == skill_id)
    if verdict:
        q = q.where(m.DriftEval.verdict == verdict)
        cq = cq.where(m.DriftEval.verdict == verdict)
    total = (await s.execute(cq)).scalar_one()
    rows = (
        (
            await s.execute(
                q.order_by(m.DriftEval.created_at.desc(), m.DriftEval.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return rows, total


# ---------------------------------------------------------------- reports


async def create_report(
    s: AsyncSession, org_id: str, skill_id: str, run_id: str, kind: str,
    payload: dict, badge_state: str, signature: str,
) -> m.Report:
    r = m.Report(
        id=_id(), org_id=org_id, skill_id=skill_id, run_id=run_id, kind=kind,
        payload=payload, badge_state=badge_state, signature=signature,
        created_at=ts_now(),
    )
    s.add(r)
    await s.flush()
    return r


async def get_report(s: AsyncSession, report_id: str, org_id: str | None = None) -> m.Report | None:
    q = select(m.Report).where(m.Report.id == report_id)
    if org_id:
        q = q.where(m.Report.org_id == org_id)
    return (await s.execute(q)).scalar_one_or_none()


async def latest_report_for_skill(s: AsyncSession, skill_id: str) -> m.Report | None:
    return (
        await s.execute(
            select(m.Report)
            .where(m.Report.skill_id == skill_id)
            .order_by(m.Report.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def list_reports(
    s: AsyncSession, org_id: str, skill_id: str | None = None,
    offset: int = 0, limit: int = 50,
) -> tuple[list[m.Report], int]:
    q = select(m.Report).where(m.Report.org_id == org_id)
    cq = select(func.count()).select_from(m.Report).where(m.Report.org_id == org_id)
    if skill_id:
        q = q.where(m.Report.skill_id == skill_id)
        cq = cq.where(m.Report.skill_id == skill_id)
    total = (await s.execute(cq)).scalar_one()
    rows = (
        (
            await s.execute(
                q.order_by(m.Report.created_at.desc(), m.Report.id.desc())
                .offset(offset)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return rows, total


# ---------------------------------------------------------------- events / webhooks


async def create_event(
    s: AsyncSession, org_id: str, type_: str, payload: dict
) -> m.Event:
    e = m.Event(id=_id(), org_id=org_id, type=type_, payload=payload, created_at=ts_now())
    s.add(e)
    await s.flush()
    return e


async def undelivered_events(s: AsyncSession, limit: int = 100) -> list[m.Event]:
    return (
        (
            await s.execute(
                select(m.Event)
                .where(m.Event.delivered_at.is_(None))
                .order_by(m.Event.created_at)
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )


async def mark_event_delivered(
    s: AsyncSession, event_id: str, error: str | None = None
) -> None:
    """Success: mark delivered. Failure: record the error, keep it pending
    (the outbox retries on the next drain; ops alerting reads delivery_error)."""
    if error:
        await s.execute(
            update(m.Event)
            .where(m.Event.id == event_id)
            .values(delivery_error=error[:2000])
        )
    else:
        await s.execute(
            update(m.Event)
            .where(m.Event.id == event_id)
            .values(delivered_at=ts_now(), delivery_error=None)
        )


async def create_webhook(
    s: AsyncSession, org_id: str, url: str, secret: str, events: list[str]
) -> m.Webhook:
    w = m.Webhook(
        id=_id(), org_id=org_id, url=url, secret=secret, events=events,
        active=True, created_at=ts_now(),
    )
    s.add(w)
    await s.flush()
    return w


async def list_webhooks_for_event(s: AsyncSession, org_id: str, event_type: str) -> list[m.Webhook]:
    rows = (
        (
            await s.execute(
                select(m.Webhook).where(m.Webhook.org_id == org_id, m.Webhook.active.is_(True))
            )
        )
        .scalars()
        .all()
    )
    return [w for w in rows if not w.events or event_type in (w.events or [])]


async def list_webhooks(s: AsyncSession, org_id: str) -> list[m.Webhook]:
    return (
        (
            await s.execute(
                select(m.Webhook)
                .where(m.Webhook.org_id == org_id)
                .order_by(m.Webhook.created_at)
            )
        )
        .scalars()
        .all()
    )


# ---------------------------------------------------------------- model keys


async def store_model_key(
    s: AsyncSession, org_id: str, label: str, provider: str, ciphertext: str
) -> m.ModelKey:
    existing = (
        await s.execute(
            select(m.ModelKey).where(
                m.ModelKey.org_id == org_id,
                m.ModelKey.provider == provider,
                m.ModelKey.label == label,
            )
        )
    ).scalar_one_or_none()
    if existing:
        existing.ciphertext = ciphertext
        await s.flush()
        return existing
    k = m.ModelKey(
        id=_id(), org_id=org_id, label=label, provider=provider,
        ciphertext=ciphertext, created_at=ts_now(),
    )
    s.add(k)
    await s.flush()
    return k


async def get_model_key(
    s: AsyncSession, org_id: str, provider: str, label: str = "default"
) -> m.ModelKey | None:
    return (
        await s.execute(
            select(m.ModelKey).where(
                m.ModelKey.org_id == org_id,
                m.ModelKey.provider == provider,
                m.ModelKey.label == label,
            )
        )
    ).scalar_one_or_none()


# ---------------------------------------------------------------- audit


async def add_audit(
    s: AsyncSession, action: str, actor: str = "system", org_id: str | None = None,
    target: str = "",
) -> None:
    s.add(
        m.AuditLog(
            id=_id(), org_id=org_id, actor=actor, action=action,
            target=target, created_at=ts_now(),
        )
    )
    await s.flush()


# ---------------------------------------------------------------- queue (jobs)


async def enqueue_job(
    s: AsyncSession, type_: str, payload: dict, run_at: float | None = None,
    max_attempts: int = 5, dedupe_key: str | None = None,
) -> m.Job | None:
    """Enqueue a job; returns None when an identical queued job exists
    (dedupe_key guards against duplicate fan-out on repeated triggers)."""
    if dedupe_key:
        existing = (
            await s.execute(
                select(m.Job).where(
                    m.Job.dedupe_key == dedupe_key,
                    m.Job.status.in_(("queued", "claimed")),
                )
            )
        ).scalar_one_or_none()
        if existing:
            return None
    job = m.Job(
        id=_id(), type=type_, payload=payload, status="queued",
        max_attempts=max_attempts, run_at=run_at or ts_now(),
        dedupe_key=dedupe_key, created_at=ts_now(), updated_at=ts_now(),
    )
    s.add(job)
    await s.flush()
    return job


async def claim_next_job(s: AsyncSession, worker_id: str, when: float) -> m.Job | None:
    """Claim the next runnable job.

    Postgres: SELECT ... FOR UPDATE SKIP LOCKED -> safe multi-worker claim.
    SQLite: optimistic claim (UPDATE ... WHERE id=? AND status='queued');
    writes are serialized by SQLite anyway, rowcount==1 decides the winner.
    """
    if s.bind is not None and s.bind.dialect.name == "postgresql":
        row = (
            await s.execute(
                select(m.Job)
                .where(m.Job.status == "queued", m.Job.run_at <= when)
                .order_by(m.Job.run_at, m.Job.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        row.status = "claimed"
        row.locked_by = worker_id
        row.locked_at = when
        row.attempts += 1
        row.updated_at = when
        await s.flush()
        return row

    for _ in range(3):  # optimistic retries under contention
        row = (
            await s.execute(
                select(m.Job)
                .where(m.Job.status == "queued", m.Job.run_at <= when)
                .order_by(m.Job.run_at, m.Job.created_at)
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        res = await s.execute(
            update(m.Job)
            .where(m.Job.id == row.id, m.Job.status == "queued")
            .values(
                status="claimed", locked_by=worker_id, locked_at=when,
                attempts=row.attempts + 1, updated_at=when,
            )
        )
        if res.rowcount == 1:
            await s.refresh(row)
            return row
    return None


async def complete_job(s: AsyncSession, job_id: str, when: float) -> None:
    await s.execute(
        update(m.Job)
        .where(m.Job.id == job_id)
        .values(status="done", updated_at=when, locked_by=None)
    )


async def fail_job(
    s: AsyncSession, job: m.Job, error: str, when: float, backoff_base_s: float = 1.0
) -> m.Job:
    """Retry with exponential backoff, or dead-letter after max attempts."""
    job.last_error = error[:4000]
    job.updated_at = when
    if job.attempts >= job.max_attempts:
        job.status = "dead"
        job.locked_by = None
        await s.flush()
        return job
    backoff = backoff_base_s * (2 ** (job.attempts - 1))
    job.status = "queued"
    job.run_at = when + backoff
    job.locked_by = None
    await s.flush()
    return job


async def requeue_stale_claims(s: AsyncSession, older_than_s: float, when: float) -> int:
    """Crash recovery: requeue jobs claimed by a dead worker."""
    res = await s.execute(
        update(m.Job)
        .where(m.Job.status == "claimed", m.Job.locked_at < when - older_than_s)
        .values(status="queued", locked_by=None, locked_at=None, updated_at=when)
    )
    return res.rowcount or 0


async def queue_depth(s: AsyncSession, status: str = "queued") -> int:
    return (
        await s.execute(
            select(func.count()).select_from(m.Job).where(m.Job.status == status)
        )
    ).scalar_one()


async def get_job(s: AsyncSession, job_id: str) -> m.Job | None:
    return await s.get(m.Job, job_id)


async def list_jobs(s: AsyncSession, status: str | None = None, limit: int = 100) -> list[m.Job]:
    q = select(m.Job)
    if status:
        q = q.where(m.Job.status == status)
    rows = (
        await s.execute(q.order_by(m.Job.created_at).limit(limit))
    ).scalars().all()
    return list(rows)


# ---------------------------------------------------------------- rate limits


async def consume_rate_limit(
    s: AsyncSession, token_id: str, when: float, limit: int, window_s: float = 60.0
) -> tuple[bool, int]:
    """Fixed-window counter; correct across API replicas (DB-backed).

    Returns (allowed, remaining_after_this_request).
    """
    window_start = math.floor(when / window_s) * window_s
    expires_at = window_start + window_s * 2
    for _ in range(3):
        try:
            async with s.begin_nested():  # savepoint, not full rollback
                await s.execute(
                    text(
                        "INSERT INTO rate_limit_hits (token_id, window_start, count, expires_at) "
                        "VALUES (:t, :w, 1, :e)"
                    ),
                    {"t": token_id, "w": window_start, "e": expires_at},
                )
            return True, limit - 1
        except IntegrityError:
            pass  # window row exists -> take the update path below
        res = await s.execute(
            text(
                "UPDATE rate_limit_hits SET count = count + 1 "
                "WHERE token_id = :t AND window_start = :w"
            ),
            {"t": token_id, "w": window_start},
        )
        if res.rowcount == 1:
            row = (
                await s.execute(
                    text("SELECT count FROM rate_limit_hits WHERE token_id=:t AND window_start=:w"),
                    {"t": token_id, "w": window_start},
                )
            ).fetchone()
            count = row[0] if row else 0
            return count <= limit, max(0, limit - count)
    return True, limit  # fail-open on pathological contention; alarms fire elsewhere


async def cleanup_rate_limits(s: AsyncSession, when: float) -> int:
    res = await s.execute(
        delete(m.RateLimitHit).where(m.RateLimitHit.expires_at < when)
    )
    return res.rowcount or 0


# ---------------------------------------------------------------- stats (ops)


async def admin_stats(s: AsyncSession) -> dict:
    async def _count(model, *conditions):
        q = select(func.count()).select_from(model)
        for c in conditions:
            q = q.where(c)
        return (await s.execute(q)).scalar_one()

    return {
        "orgs": await _count(m.Org),
        "skills": await _count(m.Skill),
        "active_skills": await _count(m.Skill, m.Skill.active.is_(True)),
        "runs_total": await _count(m.Run),
        "runs_succeeded": await _count(m.Run, m.Run.status == "succeeded"),
        "runs_failed": await _count(m.Run, m.Run.status == "failed"),
        "drift_major": await _count(m.DriftEval, m.DriftEval.verdict == "major"),
        "drift_minor": await _count(m.DriftEval, m.DriftEval.verdict == "minor"),
        "jobs_queued": await _count(m.Job, m.Job.status == "queued"),
        "jobs_dead": await _count(m.Job, m.Job.status == "dead"),
        "events_pending": await _count(m.Event, m.Event.delivered_at.is_(None)),
        "generated_at": datetime.now(tz=UTC).isoformat(),
    }


def _id() -> str:
    from ..domain.types import new_id

    return new_id()
