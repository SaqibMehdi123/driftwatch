"""DriftWatch CLI (M7 user surface).

Commands (plan Listing 1 alignment):
  driftwatch init --repo owner/repo@ref | --local-dir DIR    ingest skills
  driftwatch check [--skill ID | --all] --model MODEL         run suite (baseline first)
  driftwatch report [--skill ID] [--markdown]                 latest drift report
  driftwatch watch [--simulate provider/model/version]       model-update watch
  driftwatch serve / worker / migrate / org / key / demo      operations
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

from . import __version__
from .config import get_settings, reset_settings
from .db import Database, migrate
from .db import repo as r
from .domain.types import now
from .log import bind_logger, configure_logging
from .m1_adapters.github import FakeGitHubClient, GitHubClient
from .m1_adapters.ingester import ingest_repo
from .m2_suite.approval import approve_suite, create_draft
from .m3_execution.runner import execute_run
from .m3_execution.vault import make_vault
from .m4_watch.feeds import Release
from .worker import HANDLERS

log = bind_logger(__name__, module="cli")


# ---------------------------------------------------------------- helpers


def _db() -> Database:
    return Database.create()


async def _org_or_fail(s, slug: str):
    org = await r.get_org_by_slug(s, slug)
    if not org:
        sys.exit(f"error: org '{slug}' not found (create one: driftwatch org)")
    return org


def _ok(msg: str) -> None:
    print(f"  ok  {msg}")


def _fail(msg: str) -> None:
    print(f"fail  {msg}")
    raise SystemExit(1)


# ---------------------------------------------------------------- commands


async def cmd_init(args) -> None:
    settings = get_settings()
    db = _db()
    await migrate(db.engine)
    async with db.session() as s:
        org = await _org_or_fail(s, args.org)
        if args.local_dir:
            if not os.path.isdir(args.local_dir):
                _fail(f"not a directory: {args.local_dir}")
            files = _scan_local_dir(args.local_dir)
            ref = args.local_dir.rstrip("/") + "@local"
            client: FakeGitHubClient | GitHubClient = FakeGitHubClient(
                repos={ref: files}
            )
        else:
            ref = args.repo
            client = GitHubClient(token=settings.extra.get("github_token", ""))
        report = await ingest_repo(s, org.id, ref, client)
        await s.commit()
        await client.aclose()
        print(f"ingested {len(report.upserted)} skill(s) from {ref}")
        for name in report.upserted:
            _ok(name)
        for f in report.failed:
            print(f"skip  {f['path']}: {f['error']}")
    await db.dispose()


def _scan_local_dir(root: str) -> dict[str, str]:
    files: dict[str, str] = {}
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            if fn != "SKILL.md" and not (fn == "evals.json" and dirpath.endswith("evals")):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            with open(full, encoding="utf-8", errors="replace") as fh:
                files[rel] = fh.read()
    if not files:
        _fail(f"no SKILL.md found under {root}")
    return files


async def cmd_check(args) -> None:
    db = _db()
    await migrate(db.engine)
    settings = get_settings()
    async with db.session() as s:
        org = await _org_or_fail(s, args.org)
        if args.all:
            skills, _ = await r.list_skills(s, org.id, active=True, limit=1000)
        else:
            skills = []
            for ident in (args.skill or "").split(","):
                ident = ident.strip()
                if not ident:
                    continue
                sk = (
                    await r.get_skill(s, ident, org.id)
                    if len(ident) == 32 and ident.isalnum()
                    else (await _skill_by_name(s, org.id, ident))
                )
                if not sk:
                    _fail(f"skill not found: {ident}")
                skills.append(sk)
        if not skills:
            _fail("no skills matched (use --skill ID | --all)")
        from .m3_execution.model_client import make_model_client

        client = make_model_client()
        vault = make_vault()
        for skill in skills:
            suite = await r.latest_suite(s, skill.id, status="approved")
            if not suite:
                draft = await create_draft(s, org.id, skill.id)
                _ok(f"drafted suite v{draft.version} for {skill.name} "
                    f"({len(draft.cases)} cases)")
                if not args.yes:
                    answer = input(f"approve suite for {skill.name}? [y/N] ")
                    if answer.strip().lower() != "y":
                        print("aborted (suite left in draft)")
                        continue
                result = await approve_suite(s, org.id, draft.id, "cli")
                suite = result["suite"]
                run_id = result["run"].id
                await s.commit()
                outcome = await execute_run(s, run_id, client, vault)
                await s.commit()
                _ok(f"baseline: {outcome.get('dimensions')}")
            else:
                run = await r.create_run(
                    s, org.id, skill.id, suite.id, kind="manual",
                    model_id=args.model or settings.default_model_id,
                )
                await r.enqueue_job(
                    s, "run_suite", {"run_id": run.id, "org_id": org.id},
                    dedupe_key=f"run:{run.id}",
                )
                await s.commit()
                outcome = await execute_run(s, run.id, client, vault)
                await s.commit()
                print(
                    f"{skill.name}: {outcome.get('status')} "
                    f"{json.dumps(outcome.get('dimensions', {}))}"
                )
    await db.dispose()


async def _skill_by_name(s, org_id: str, name: str):
    skills, _ = await r.list_skills(s, org_id, limit=1000)
    for sk in skills:
        if sk.name == name or sk.id == name:
            return sk
    return None


async def cmd_report(args) -> None:
    db = _db()
    await migrate(db.engine)
    async with db.session() as s:
        org = await _org_or_fail(s, args.org)
        from .m6_reporting.render import render_markdown

        if args.skill:
            skill = (
                await r.get_skill(s, args.skill, org.id)
                if len(args.skill) == 32 and args.skill.isalnum()
                else await _skill_by_name(s, org.id, args.skill)
            )
            if not skill:
                _fail(f"skill not found: {args.skill}")
            report = await r.latest_report_for_skill(s, skill.id)
            if not report:
                _fail("no report yet for this skill (run a non-baseline check first)")
        else:
            rows, _total = await r.list_reports(s, org.id, limit=1)
            if not rows:
                _fail("no reports yet (run a non-baseline check first)")
            report = rows[0]
        print(render_markdown(report.payload))
    await db.dispose()


async def cmd_watch(args) -> None:
    db = _db()
    await migrate(db.engine)
    async with db.session() as s:
        if args.simulate:
            provider, _, rest = args.simulate.partition("/")
            model_id, _, version = rest.partition("/")
            if not (provider and model_id and version):
                _fail("--simulate expects provider/model_id/version")
            from .m4_watch.detector import process_releases

            release = Release(
                provider=provider, model_id=model_id, version=version,
                released_at=now(),
            )
            summary = await process_releases(s, [release])
            await s.commit()
            print(json.dumps(summary, indent=2))
        else:
            handler = HANDLERS["watch_feeds"]
            summary = await handler(s, None)
            await s.commit()
            print(json.dumps(summary, indent=2, default=str))
    await db.dispose()


def cmd_serve(args) -> None:
    """Sync: uvicorn owns its event loop."""
    import uvicorn

    settings = get_settings()
    configure_logging(settings.log_level)

    async def _migrate():
        db = Database.create()
        await migrate(db.engine)
        await db.dispose()

    asyncio.run(_migrate())
    uvicorn.run(
        "driftwatch.m7_control.api:get_app",
        host=args.host or settings.api_host,
        port=args.port or settings.api_port,
        factory=True,
        log_config=None,
    )


async def cmd_worker(args) -> None:
    from .worker.service import run_worker

    await run_worker(max_jobs=args.max_jobs)


async def cmd_org(args) -> None:
    from .m7_control.auth import generate_token, hash_token

    db = _db()
    await migrate(db.engine)
    async with db.session() as s:
        if await r.get_org_by_slug(s, args.slug):
            _fail(f"slug already exists: {args.slug}")
        org = await r.create_org(s, args.name, args.slug, plan=args.plan)
        token = generate_token()
        await r.create_token(
            s, org.id, hash_token(token), name="default", scopes="read,write"
        )
        await s.commit()
        print(f"org: {org.slug} ({org.id})")
        print(f"api token (store it now): {token}")
    await db.dispose()


async def cmd_key(args) -> None:
    db = _db()
    await migrate(db.engine)
    async with db.session() as s:
        org = await _org_or_fail(s, args.org)
        vault = make_vault()
        await r.store_model_key(
            s, org.id, args.label, args.provider, vault.encrypt(args.api_key)
        )
        await s.commit()
        print(f"stored BYOK key for {args.provider} (label: {args.label})")
    await db.dispose()


async def cmd_migrate(_args) -> None:
    db = _db()
    applied = await migrate(db.engine)
    print(f"applied: {applied or 'nothing (already current)'}")
    await db.dispose()


async def cmd_demo(_args) -> None:
    from .demo import run_demo

    await run_demo()


# ---------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="driftwatch",
        description="Skill Drift Maintenance Layer - CI for agent skills",
    )
    p.add_argument("--version", action="version", version=f"driftwatch {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def org_arg(sp):
        sp.add_argument("--org", default="default", help="org slug (default: default)")

    sp = sub.add_parser("init", help="ingest skills from a repo or local dir")
    org_arg(sp)
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--repo", help="GitHub repo ref owner/repo@branch")
    g.add_argument("--local-dir", help="local directory containing skills")
    sp.set_defaults(fn=cmd_init)

    sp = sub.add_parser("check", help="draft/approve suite + run it")
    org_arg(sp)
    sp.add_argument("--skill", help="skill id or name")
    sp.add_argument("--all", action="store_true", help="all active skills")
    sp.add_argument("--model", help="model id to run against")
    sp.add_argument("--yes", action="store_true", help="approve drafts without asking")
    sp.set_defaults(fn=cmd_check)

    sp = sub.add_parser("report", help="latest drift report")
    org_arg(sp)
    sp.add_argument("--skill", help="skill id or name")
    sp.add_argument("--markdown", action="store_true")
    sp.set_defaults(fn=cmd_report)

    sp = sub.add_parser("watch", help="model-update watch (once)")
    sp.add_argument("--simulate", metavar="PROVIDER/MODEL/VERSION",
                    help="inject a release through the real M4 pipeline")
    sp.set_defaults(fn=cmd_watch)

    sp = sub.add_parser("serve", help="run the API server")
    sp.add_argument("--host"), sp.add_argument("--port", type=int)
    sp.set_defaults(fn=cmd_serve)

    sp = sub.add_parser("worker", help="run the job worker")
    sp.add_argument("--max-jobs", type=int, default=None)
    sp.set_defaults(fn=cmd_worker)

    sp = sub.add_parser("org", help="create an org + api token")
    sp.add_argument("--name", required=True)
    sp.add_argument("--slug", required=True)
    sp.add_argument("--plan", default="team", choices=["free", "team", "business", "enterprise"])
    sp.set_defaults(fn=cmd_org)

    sp = sub.add_parser("key", help="store a BYOK model key (encrypted)")
    org_arg(sp)
    sp.add_argument("--provider", default="anthropic")
    sp.add_argument("--label", default="default")
    sp.add_argument("--api-key", required=True)
    sp.set_defaults(fn=cmd_key)

    sp = sub.add_parser("migrate", help="run DB migrations")
    sp.set_defaults(fn=cmd_migrate)

    sp = sub.add_parser("demo", help="end-to-end demo with simulated drift")
    sp.set_defaults(fn=cmd_demo)

    return p


def main(argv: list[str] | None = None) -> int:
    reset_settings()
    args = build_parser().parse_args(argv)
    configure_logging(get_settings().log_level)
    result = args.fn(args)
    import inspect

    if inspect.isawaitable(result):
        asyncio.run(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
