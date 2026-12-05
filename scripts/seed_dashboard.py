#!/usr/bin/env python3
"""Seed the DriftWatch dashboard database with realistic demo data.

Runs the REAL pipeline (ingest -> suite -> approve -> baseline -> releases ->
worker drains -> drift evals -> signed reports) against a persistent SQLite
database, then backdates rows so the dashboard shows a believable multi-week
history. A known demo token is written to data/demo_token.txt for the
dashboard login page.

Usage:  python scripts/seed_dashboard.py [--keep-db]
"""

from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

# Repo root = parent of this scripts/ directory (portable across machines).
BASE = str(Path(__file__).resolve().parent.parent)
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)

DB_PATH = os.path.join(DATA, "dashboard.db")
DB_URL = f"sqlite+aiosqlite:///{DB_PATH}"
ENV_PATH = os.path.join(DATA, "dashboard.env")
TOKEN_PATH = os.path.join(DATA, "demo_token.txt")
USER_PATH = os.path.join(DATA, "demo_user.txt")
DEMO_EMAIL = "demo@driftwatch.dev"
DEMO_PASSWORD = "driftwatch-demo-2026"


# ---------------------------------------------------------------- env bootstrap
def ensure_env() -> dict[str, str]:
    """Create/refresh the shared dashboard env (secret + admin key)."""
    values: dict[str, str] = {}
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    values[k] = v
    values.setdefault("DW_SECRET_KEY", secrets.token_hex(24))
    values.setdefault("DW_ADMIN_API_KEY", "dwak_" + secrets.token_hex(16))
    values["DW_DATABASE_URL"] = DB_URL
    values["DW_MOCK_DEGRADED_MODELS"] = "claude-4-7"
    values["DW_DEMO_TOKEN_FILE"] = TOKEN_PATH
    with open(ENV_PATH, "w", encoding="utf-8") as fh:
        for k, v in values.items():
            fh.write(f"{k}={v}\n")
    return values


ENV = ensure_env()
for _k, _v in ENV.items():
    os.environ[_k] = _v

sys.path.insert(0, BASE)

import asyncio  # noqa: E402

from driftwatch.config import get_settings  # noqa: E402
from driftwatch.db import Database, migrate  # noqa: E402
from driftwatch.db import repo as r  # noqa: E402
from driftwatch.db.models import (  # noqa: E402
    AuditLog,
    Baseline,
    DriftEval,
    Event,
    ModelRelease,
    Report,
    Run,
    Skill,
    Suite,
    Trigger,
)
from driftwatch.domain.types import now  # noqa: E402
from driftwatch.m1_adapters.ingester import RepoSnapshot, ingest_repo  # noqa: E402
from driftwatch.m2_suite.approval import approve_suite, create_draft  # noqa: E402
from driftwatch.m3_execution.model_client import make_model_client  # noqa: E402
from driftwatch.m3_execution.runner import execute_run  # noqa: E402
from driftwatch.m3_execution.vault import make_vault  # noqa: E402
from driftwatch.m4_watch.detector import monitor_sla, process_releases  # noqa: E402
from driftwatch.m4_watch.feeds import Release  # noqa: E402
from driftwatch.worker.service import tick_once  # noqa: E402

DAY = 86400.0
HOUR = 3600.0

REPO_A = "northwind/agent-skills@main"
REPO_B = "northwind/support-automation@main"

SKILLS_A = [
    ("monthly-close",
     "Runs the accounting monthly close checklist with reconciliation and journal entries.",
     "1. Pull the trial balance from the ledger\n2. Reconcile every suspense account\n"
     "3. Post adjusting journal entries\n4. Generate the close report"),
    ("eu-ai-act-registry",
     "Maintains the EU AI Act conformity registry with risk classification and logging evidence.",
     "1. Classify each system by risk tier\n2. Record technical documentation links\n"
     "3. Attach logging evidence\n4. Export the registry for auditors"),
    ("vendor-risk-scan",
     "Screens vendors for sanctions, adverse media and financial risk signals before onboarding.",
     "1. Screen the vendor against sanctions lists\n2. Search adverse media coverage\n"
     "3. Score financial risk signals\n4. Draft the onboarding risk memo"),
    ("invoice-disputes",
     "Resolves customer invoice disputes with credit-note issuance and dunning escalation.",
     "1. Verify the disputed line items\n2. Classify the dispute reason\n"
     "3. Issue credit notes where justified\n4. Escalate unresolved disputes to dunning"),
]

SKILLS_B = [
    ("refund-escalation",
     "Handles refund escalations beyond front-line limits with fraud checks and approval routing.",
     "1. Re-verify the refund request details\n2. Run the fraud checklist\n"
     "3. Route to the approval matrix\n4. Notify the customer of the outcome"),
    ("churn-save-playbook",
     "Executes retention playbooks for at-risk accounts with save offers and follow-up tasks.",
     "1. Pull the account health summary\n2. Select the retention playbook\n"
     "3. Draft the save offer\n4. Schedule follow-up tasks"),
    ("usage-anomaly-audit",
     "Audits billing usage anomalies, flags suspicious metering and drafts customer notices.",
     "1. Pull the metering timeline\n2. Flag suspicious usage steps\n"
     "3. Quantify the billing impact\n4. Draft the customer notice"),
    ("onboarding-wizard",
     "Guides new customers through workspace setup, integrations and first-value milestones.",
     "1. Provision the customer workspace\n2. Connect core integrations\n"
     "3. Import baseline data\n4. Confirm the first-value milestone"),
]

SKILL_PENDING = ("q4-board-deck",
                 "Assembles the quarterly board deck from metrics warehouses with variance commentary.",
                 "1. Pull quarterly metrics from the warehouse\n2. Compute variance vs plan\n"
                 "3. Draft commentary per section\n4. Export the board deck")


def skill_files(name: str, desc: str, steps: str) -> dict[str, str]:
    return RepoSnapshot.build_skill(
        name=name, description=desc,
        body="## Usage\n" + "\n".join(steps.splitlines()),
    )


async def drain(db: Database, worker: str = "seeder") -> int:
    """Run the real worker loop until the queue is empty."""
    ticks = 0
    while True:
        async with db.session() as s:
            depth = await r.queue_depth(s)
        if depth == 0 or ticks > 2000:
            return ticks
        await tick_once(db, worker)
        ticks += 1


async def main(keep_db: bool) -> None:
    settings = get_settings()
    assert settings.database_url == DB_URL, "env mismatch"

    if not keep_db and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
    db = Database.create(DB_URL)
    await migrate(db.engine)

    # ---- org + demo user + known demo token --------------------------------
    async with db.session() as s:
        org = await r.create_org(s, "Northwind Agents", "northwind", plan="business")
        from driftwatch.m7_control.auth import hash_password

        user = await r.create_user(
            s, DEMO_EMAIL, hash_password(DEMO_PASSWORD), org.id,
            name="Dana Whitfield",
        )
        token = "dwt_" + secrets.token_hex(16)
        await r.create_token(
            s, org.id, _hash(token), name="dashboard", scopes="read,write",
            user_id=user.id,
        )
        await r.add_audit(s, "org.created", actor="seeder", org_id=org.id,
                          target=org.slug)
        await r.add_audit(s, "user.registered", actor=DEMO_EMAIL,
                          org_id=org.id, target=user.id)
        await s.commit()
        org_id = org.id
    with open(TOKEN_PATH, "w", encoding="utf-8") as fh:
        fh.write(token + "\n")
    os.chmod(TOKEN_PATH, 0o600)
    with open(USER_PATH, "w", encoding="utf-8") as fh:
        fh.write(f"{DEMO_EMAIL}\n{DEMO_PASSWORD}\n")
    os.chmod(USER_PATH, 0o600)
    print(f"[1] org northwind created; demo user {DEMO_EMAIL} "
          f"(password -> {USER_PATH}); demo token -> {TOKEN_PATH}")

    # ---- ingest skills (2 fake repos, real parser path) ---------------------
    files_a: dict[str, str] = {}
    for name, desc, steps in SKILLS_A:
        files_a.update(skill_files(name, desc, steps))
    files_b: dict[str, str] = {}
    for name, desc, steps in SKILLS_B + [SKILL_PENDING]:
        files_b.update(skill_files(name, desc, steps))

    async with db.session() as s:
        rep_a = await ingest_repo(s, org_id, REPO_A,
                                  RepoSnapshot(REPO_A, files_a).as_fake_client())
        rep_b = await ingest_repo(s, org_id, REPO_B,
                                  RepoSnapshot(REPO_B, files_b).as_fake_client())
        await s.commit()
    print(f"[2] ingested {len(rep_a.upserted)} + {len(rep_b.upserted)} skills")

    # ---- suites + baselines on the good model (claude-4-6) ------------------
    client = make_model_client()
    vault = make_vault()
    baseline_skills: list[str] = []
    async with db.session() as s:
        skills, _ = await r.list_skills(s, org_id, active=True, limit=100)
        for sk in skills:
            if sk.name == SKILL_PENDING[0]:
                continue  # left as draft for the dashboard approval demo
            draft = await create_draft(s, org_id, sk.id)
            result = await approve_suite(s, org_id, draft.id, "dana@northwind.io")
            await s.commit()
            await execute_run(s, result["run"].id, client, vault)
            await s.commit()
            baseline_skills.append(sk.id)
    print(f"[3] approved suites + baselines for {len(baseline_skills)} skills")

    # ---- manual runs on a healthy alternate model ---------------------------
    async with db.session() as s:
        for sk_id in baseline_skills[:4]:
            suite = await r.latest_suite(s, sk_id, status="approved")
            run = await r.create_run(s, org_id, sk_id, suite.id, kind="manual",
                                     model_id="gpt-5-1")
            await r.enqueue_job(s, "run_suite",
                                 {"run_id": run.id, "org_id": org_id},
                                 dedupe_key=f"run:{run.id}")
        await s.commit()
    print(f"[4] queued manual runs on gpt-5-1, draining: {await drain(db)} ticks")

    # ---- release timeline through the REAL M4 pipeline ----------------------
    # R1 (14d ago): claude-4-7 ships and degrades -> MAJOR drift everywhere
    async with db.session() as s:
        summary = await process_releases(s, [Release(
            provider="anthropic", model_id="claude-4-7", version="2026-11-10",
            released_at=now() - 14 * DAY,
            notes={"change": "new reasoning defaults; tool-calling regression"},
        )])
        await s.commit()
    print(f"[5] release claude-4-7: {summary}")
    print(f"    drained: {await drain(db)} ticks")

    # second strike on two skills (manual confirmation runs on the bad model)
    async with db.session() as s:
        for sk_name in ("invoice-disputes", "refund-escalation"):
            sk = await _skill_by_name(s, org_id, sk_name)
            suite = await r.latest_suite(s, sk.id, status="approved")
            run = await r.create_run(s, org_id, sk.id, suite.id, kind="manual",
                                     model_id="claude-4-7")
            await r.enqueue_job(s, "run_suite",
                                 {"run_id": run.id, "org_id": org_id},
                                 dedupe_key=f"run:{run.id}")
        await s.commit()
    print(f"[6] confirmation runs on claude-4-7, draining: {await drain(db)} ticks")

    # R2 (7d ago): gpt-5-2 ships clean -> no drift, passing badges
    async with db.session() as s:
        summary = await process_releases(s, [Release(
            provider="openai", model_id="gpt-5-2", version="2026-11-24",
            released_at=now() - 7 * DAY,
            notes={"change": "speed improvement; stable behavior"},
        )])
        await s.commit()
    print(f"[7] release gpt-5-2: {summary}")
    print(f"    drained: {await drain(db)} ticks")

    # R3 (30h ago): claude-4-8 ships clean -> passing; SLA window still OPEN
    async with db.session() as s:
        summary = await process_releases(s, [Release(
            provider="anthropic", model_id="claude-4-8", version="2026-12-04",
            released_at=now() - 30 * HOUR,
            notes={"change": "longer context; behavior preserved"},
        )])
        await s.commit()
    print(f"[8] release claude-4-8 (SLA open): {summary}")
    print(f"    drained: {await drain(db)} ticks")

    # ---- draft suite for the pending skill (dashboard approval demo) --------
    async with db.session() as s:
        sk = await _skill_by_name(s, org_id, SKILL_PENDING[0])
        draft = await create_draft(s, org_id, sk.id)
        await s.commit()
        print(f"[9] draft suite v{draft.version} left pending for "
              f"{SKILL_PENDING[0]} ({len(draft.cases)} cases)")

    # ---- webhook + BYOK key --------------------------------------------------
    async with db.session() as s:
        await r.create_webhook(
            s, org_id, "https://hooks.slack.com/services/T02NW/ops-alerts",
            secrets.token_hex(16),
            ["drift.alert", "model_update.detected", "sla.breached"],
        )
        await r.store_model_key(s, org_id, "production", "anthropic",
                               make_vault().encrypt("sk-ant-demo-000000"))
        await s.commit()
    print("[10] webhook + BYOK key stored")

    # SLA monitor pass (real M4 path; no breaches expected - re-runs succeeded)
    async with db.session() as s:
        breaches = await monitor_sla(s, now())
        await s.commit()
    print(f"[10b] SLA monitor: {len(breaches)} breach(es)")


def _hash(token: str) -> str:
    from driftwatch.m7_control.auth import hash_token
    return hash_token(token)


async def _skill_by_name(s, org_id: str, name: str):
    skills, _ = await r.list_skills(s, org_id, limit=1000)
    for sk in skills:
        if sk.name == name:
            return sk
    raise KeyError(name)


# ---------------------------------------------------------------- backdating
async def backdate(db: Database) -> None:
    """Spread created_at/started_at/finished_at across a realistic window."""
    t = now()
    async with db.session() as s:
        # releases
        rel_time: dict[str, float] = {}
        for rel in (await s.execute(_all(ModelRelease))).scalars():
            offset = {"claude-4-7": 14 * DAY, "gpt-5-2": 7 * DAY,
                      "claude-4-8": 30 * HOUR}.get(rel.model_id, DAY)
            rel.released_at = t - offset
            rel_time[rel.id] = rel.released_at

        # skills / suites
        for i, sk in enumerate((await s.execute(_all(Skill))).scalars()):
            sk.created_at = sk.updated_at = t - 28 * DAY - i * 1800
        for i, su in enumerate((await s.execute(_all(Suite))).scalars()):
            su.created_at = t - 22 * DAY + i * 900
            if su.approved_at:
                su.approved_at = su.created_at + 1800

        # baselines follow their run
        run_time: dict[str, float] = {}
        for i, run in enumerate((await s.execute(_all(Run))).scalars()):
            if run.kind == "baseline":
                base = t - 21 * DAY - (i % 8) * 3600
            elif run.kind == "update" and run.model_id == "claude-4-7":
                base = t - 14 * DAY + (i % 8) * 420
            elif run.kind == "manual" and run.model_id == "claude-4-7":
                base = t - 13 * DAY + (i % 4) * 1800
            elif run.kind == "update" and run.model_id == "gpt-5-2":
                base = t - 7 * DAY + (i % 8) * 420
            elif run.kind == "update" and run.model_id == "claude-4-8":
                base = t - 29 * HOUR + (i % 8) * 300
            else:  # manual gpt-5-1
                base = t - 12 * DAY + (i % 4) * 3600
            run.created_at = base
            run.started_at = base + 20
            run.finished_at = base + 480 + (i % 5) * 90
            run_time[run.id] = base

        for b in (await s.execute(_all(Baseline))).scalars():
            b.created_at = run_time.get(b.run_id, t - 21 * DAY) + 600

        for d in (await s.execute(_all(DriftEval))).scalars():
            d.created_at = run_time.get(d.run_id, t - 7 * DAY) + 540
        for rep in (await s.execute(_all(Report))).scalars():
            rep.created_at = run_time.get(rep.run_id, t - 7 * DAY) + 660

        for tr in (await s.execute(_all(Trigger))).scalars():
            rel_t = rel_time.get(tr.model_release_id, t - 7 * DAY)
            tr.created_at = rel_t + 60
            if tr.fired_at:
                tr.fired_at = rel_t + 300

        for ev in (await s.execute(_all(Event))).scalars():
            etype = ev.type
            if etype == "model_update.detected":
                # nearest release by payload model
                ev.created_at = t - 14 * DAY
            elif etype == "baseline.captured":
                ev.created_at = t - 21 * DAY
            else:
                ev.created_at = t - 13.5 * DAY
            if ev.delivered_at:
                ev.delivered_at = ev.created_at + 45

        for i, a in enumerate((await s.execute(_all(AuditLog))).scalars()):
            a.created_at = t - 28 * DAY + i * 3600

        await s.commit()
    print("[11] history backdated across ~4 weeks")


def _all(model):
    from sqlalchemy import select
    return select(model)


async def finalize(db: Database) -> None:
    async with db.session() as s:
        stats = await r.admin_stats(s)
        drifts, _ = await r.list_drift_evals(s, org_id := (await r.list_org_ids(s))[0],
                                             limit=200)
        majors = sum(1 for d in drifts if d.verdict == "major")
        print("[12] admin stats:", {k: stats[k] for k in (
            "orgs", "active_skills", "runs_total", "runs_succeeded",
            "drift_major", "drift_minor")})
        print(f"     drift evals: {len(drifts)} total, {majors} major")
    await db.dispose()


async def _run_backdate_and_finalize() -> None:
    db = Database.create(DB_URL)
    await backdate(db)
    await finalize(db)


if __name__ == "__main__":
    keep = "--keep-db" in sys.argv
    asyncio.run(main(keep))
    asyncio.run(_run_backdate_and_finalize())
