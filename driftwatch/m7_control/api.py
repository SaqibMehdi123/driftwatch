"""FastAPI application factory (M7).

Lifecycle: engine/session per process, DB-backed rate limiter, request-id
correlation, JSON logging. Stateless: safe to scale horizontally behind a
load balancer (compose file runs 2 API replicas by default).

Route map (prefix /api/v1):
  POST /auth/register             public: create account + org + session token
  POST /auth/login               public: email + password -> session token
  POST /auth/logout               self: revoke the session token
  GET  /auth/me                   self: current user + org
  POST /orgs                      admin: create org (+first token)
  POST /orgs/{id}/tokens          admin: issue token
  GET  /orgs/me                   self: org info
  GET  /tokens                    self: list org API keys
  POST /tokens                    self: create an API key (shown once)
  DELETE /tokens/{id}             self: revoke an API key
  POST /skills/ingest             ingest a GitHub repo (fetch + parse + upsert)
  GET  /skills | /skills/{id}    list / detail (paginated)
  PATCH /skills/{id}              activate / deactivate a skill
  POST /skills/{id}/suite         draft a new eval suite
  GET  /suites/{id}               suite cases + status
  POST /suites/{id}/approve       approve + enqueue baseline run
  POST /runs                      enqueue a manual run
  GET  /runs | /runs/{id}         list / status
  GET  /runs/{id}/cases           per-case results
  GET  /drift                     drift verdicts (filters)
  GET  /reports | /reports/{id}   reports
  GET  /reports/{id}/badge.svg    signed badge for embedding
  GET  /matrix                    fleet compatibility matrix
  GET  /watch/releases            seen model releases
  GET  /watch/triggers            SLA triggers
  POST /watch/simulate-release    admin/test: inject a release (drives M4)
  POST /watch/sla/monitor         admin: run the SLA monitor once
  POST /keys                      store a BYOK model key (encrypted at rest)
  POST /webhooks | GET /webhooks  org webhooks (signed deliveries)
  GET  /health | /ready | /metrics  system endpoints
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings, get_settings
from ..db import Database, migrate
from ..db import repo as r
from ..domain.types import iso, now
from ..log import bind_logger, configure_logging, request_id_var
from ..m1_adapters.github import GitHubClient
from ..m1_adapters.ingester import ingest_repo
from ..m2_suite import create_draft
from ..m3_execution.vault import make_vault
from .auth import (
    generate_token,
    hash_password,
    hash_token,
    valid_email,
    verify_password,
)
from .deps import (
    AuthContext,
    client_ip,
    get_session,
    org_of,
    page_params,
    require_admin,
    require_auth,
    require_write,
)
from .metrics import inc, render_prometheus
from .ratelimit import RateLimiter

log = bind_logger(__name__, module="api")


def create_app(
    db: Database | None = None,
    run_migrations: bool = True,
    inline_outbox: bool = False,
    settings: Settings | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    app = FastAPI(
        title="DriftWatch API",
        version="0.1.0",
        description="Skill drift maintenance layer - continuous re-verification "
        "for agent skills across model updates, with SLA.",
        docs_url="/docs" if settings.env != "production" else None,
    )
    app.state.settings = settings
    app.state.inline_outbox = inline_outbox

    # ---------------------------------------------------------------- lifecycle

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database = db or Database.create()
        if run_migrations:
            await migrate(database.engine)
        app.state.db = database
        app.state.rate_limiter = RateLimiter(
            read_per_min=settings.rate_limit_per_minute,
            write_per_min=settings.rate_limit_write_per_minute,
        )
        log.info("api started", extra_fields=settings.safe_dict())
        yield
        if db is None:
            await database.dispose()

    app.router.lifespan_context = lifespan

    async def commit_or_500(session: AsyncSession):
        try:
            await session.commit()
        except Exception as e:
            await session.rollback()
            log.error("db commit failed", exc_info=True)
            raise HTTPException(500, "internal error") from e

    # ---------------------------------------------------------------- middleware

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = uuid.uuid4().hex[:12]
        request_id_var.set(rid)
        request.state.now = time.time()
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            inc("errors_5xx")
            log.error("request failed", exc_info=True)
            raise
        response.headers["X-Request-Id"] = rid
        response.headers["X-Response-Ms"] = f"{(time.perf_counter() - started) * 1000:.1f}"
        inc("route_calls")
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    # ---------------------------------------------------------------- system

    @app.get("/health", tags=["system"])
    async def health():
        return {"status": "ok", "version": app.version, "env": settings.env}

    @app.get("/ready", tags=["system"])
    async def ready():
        try:
            async with app.state.db.session() as s:
                await r.list_org_ids(s)
        except Exception as e:  # pragma: no cover
            return JSONResponse({"ready": False, "error": str(e)}, status_code=503)
        return {"ready": True}

    @app.get("/metrics", tags=["system"], response_class=PlainTextResponse)
    async def metrics():
        async with app.state.db.session() as s:
            stats = await r.admin_stats(s)
        return PlainTextResponse(render_prometheus({
            "orgs": stats["orgs"],
            "active_skills": stats["active_skills"],
            "runs_total": stats["runs_total"],
            "drift_major": stats["drift_major"],
            "jobs_queued": stats["jobs_queued"],
            "jobs_dead": stats["jobs_dead"],
        }))

    # ---------------------------------------------------------------- accounts

    async def _check_auth_rate(request: Request, session: AsyncSession) -> None:
        """Per-IP fixed window on public auth endpoints (DB-backed)."""
        key = f"auth:{client_ip(request)}"
        allowed, _ = await r.consume_rate_limit(
            session, key, request.state.now,
            settings.auth_rate_limit_per_minute, window_s=60.0,
        )
        # persist the counter immediately: login failures never commit on
        # their own, and every attempt must count toward the window
        await session.commit()
        if not allowed:
            inc("auth_rate_limited")
            raise HTTPException(
                429, "too many attempts; wait a minute and retry",
                headers={"Retry-After": "60"},
            )

    def _user_row(u) -> dict:
        return {
            "id": u.id, "email": u.email, "name": u.name,
            "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
        }

    def _org_row(o) -> dict:
        return {
            "id": o.id, "name": o.name, "slug": o.slug, "plan": o.plan,
            "created_at": iso(o.created_at),
        }

    @app.post("/api/v1/auth/register", tags=["auth"])
    async def auth_register(
        request: Request, body: dict,
        session: AsyncSession = Depends(get_session),
    ):
        """Self-serve: create account + personal org, get a session token."""
        await _check_auth_rate(request, session)
        body = body or {}
        email = (body.get("email") or "").strip().lower()
        password = body.get("password") or ""
        name = (body.get("name") or "").strip()
        org_name = (body.get("org_name") or "").strip()
        if not valid_email(email):
            raise HTTPException(400, "a valid email is required")
        if len(password) < settings.min_password_length:
            raise HTTPException(
                400, f"password must be at least {settings.min_password_length} characters"
            )
        if await r.get_user_by_email(session, email):
            raise HTTPException(409, "an account with this email already exists")

        local = email.split("@", 1)[0]
        org = await r.create_org(
            session, org_name or (f"{name}'s workspace" if name else f"{local}'s workspace"),
            await r.unique_org_slug(session, local), plan="free",
        )
        user = await r.create_user(
            session, email, hash_password(password), org.id, name=name or local,
        )
        token = generate_token()
        await r.create_token(
            session, org.id, hash_token(token), name="web session",
            scopes="read,write", user_id=user.id,
        )
        await r.add_audit(session, "user.registered", actor=email, org_id=org.id,
                          target=user.id)
        await commit_or_500(session)
        inc("users_registered")
        return {"user": _user_row(user), "org": _org_row(org), "api_token": token}

    @app.post("/api/v1/auth/login", tags=["auth"])
    async def auth_login(
        request: Request, body: dict,
        session: AsyncSession = Depends(get_session),
    ):
        """Email + password -> a fresh org-scoped session token."""
        await _check_auth_rate(request, session)
        body = body or {}
        email = (body.get("email") or "").strip().lower()
        password = body.get("password") or ""
        user = await r.get_user_by_email(session, email) if email else None
        # equalize timing for unknown emails (same PBKDF2 cost either way)
        dummy = (
            f"pbkdf2_sha256${settings.password_iterations}"
            f"${'0' * 32}${'0' * 64}"
        )
        if not verify_password(password, user.password_hash if user else dummy):
            inc("auth_failures")
            raise HTTPException(401, "invalid email or password")

        token = generate_token()
        await r.create_token(
            session, user.org_id, hash_token(token), name="web session",
            scopes="read,write", user_id=user.id,
        )
        await r.touch_user_login(session, user.id, request.state.now)
        org = await r.get_org(session, user.org_id)
        await commit_or_500(session)
        inc("logins_ok")
        return {"user": _user_row(user), "org": _org_row(org), "api_token": token}

    @app.post("/api/v1/auth/logout", tags=["auth"])
    async def auth_logout(
        auth: AuthContext = Depends(require_auth),
        session: AsyncSession = Depends(get_session),
    ):
        """Revoke the presented session token (idempotent for API keys)."""
        if not auth.admin:
            await r.revoke_token(session, auth.org_id, auth.token_id)
            await commit_or_500(session)
        return {"revoked": not auth.admin}

    @app.get("/api/v1/auth/me", tags=["auth"])
    async def auth_me(
        auth: AuthContext = Depends(require_auth),
        session: AsyncSession = Depends(get_session),
    ):
        """Who is calling: user (for web sessions) + org."""
        if auth.admin:
            raise HTTPException(400, "admin callers: use /api/v1/orgs/{id}")
        org = await r.get_org(session, auth.org_id)
        user = await r.get_user(session, auth.user_id) if auth.user_id else None
        return {
            "user": _user_row(user) if user else None,
            "org": _org_row(org) if org else None,
            "token_id": auth.token_id,
        }

    # ---------------------------------------------------------------- orgs

    @app.post("/api/v1/orgs", tags=["orgs"])
    async def create_org(
        body: dict, _: None = Depends(require_admin),
        session: AsyncSession = Depends(get_session),
    ):
        name = (body or {}).get("name", "").strip()
        slug = (body or {}).get("slug", "").strip().lower()
        plan = (body or {}).get("plan", "team")
        if not name or not slug:
            raise HTTPException(400, "name and slug are required")
        if await r.get_org_by_slug(session, slug):
            raise HTTPException(409, "slug already exists")
        org = await r.create_org(session, name, slug, plan=plan)
        token = generate_token()
        await r.create_token(
            session, org.id, hash_token(token), name="default", scopes="read,write"
        )
        await r.add_audit(session, "org.created", actor="admin", org_id=org.id, target=org.slug)
        await commit_or_500(session)
        inc("orgs_created")
        return {
            "id": org.id, "name": org.name, "slug": org.slug, "plan": org.plan,
            "api_token": token,
            "note": "store this token now; it is not retrievable later",
        }

    @app.post("/api/v1/orgs/{org_id}/tokens", tags=["orgs"])
    async def issue_token(
        org_id: str, body: dict | None, _: None = Depends(require_admin),
        session: AsyncSession = Depends(get_session),
    ):
        org = await r.get_org(session, org_id)
        if not org:
            raise HTTPException(404, "org not found")
        body = body or {}
        scopes = body.get("scopes", "read,write")
        if not set(scopes.split(",")).issubset({"read", "write", "admin"}):
            raise HTTPException(400, "invalid scopes")
        token = generate_token()
        await r.create_token(
            session, org.id, hash_token(token),
            name=body.get("name", "cli"), scopes=scopes,
        )
        await commit_or_500(session)
        return {"api_token": token, "scopes": scopes}

    @app.get("/api/v1/orgs/me", tags=["orgs"])
    async def org_me(
        auth: AuthContext = Depends(require_auth),
        session: AsyncSession = Depends(get_session),
    ):
        if auth.admin:
            raise HTTPException(400, "admin callers: use /api/v1/orgs/{id}")
        org = await r.get_org(session, auth.org_id)
        if not org:
            raise HTTPException(404, "org not found")
        return {"id": org.id, "name": org.name, "slug": org.slug, "plan": org.plan,
                "created_at": iso(org.created_at)}

    @app.get("/api/v1/admin/stats", tags=["admin"])
    async def admin_stats_endpoint(
        _: None = Depends(require_admin), session: AsyncSession = Depends(get_session),
    ):
        return await r.admin_stats(session)

    # ---------------------------------------------------------------- api keys

    @app.get("/api/v1/tokens", tags=["tokens"])
    async def tokens_list(
        auth: AuthContext = Depends(require_auth),
        session: AsyncSession = Depends(get_session),
    ):
        """Active API keys of the caller's org (hashes never leave the DB)."""
        if auth.admin:
            raise HTTPException(400, "admin callers: use /api/v1/orgs/{id}/tokens")
        rows = await r.list_tokens(session, auth.org_id)
        return {"tokens": [
            {
                "id": t.id, "name": t.name, "scopes": t.scopes,
                "created_at": iso(t.created_at), "last_used_at": iso(t.last_used_at),
                "current": t.id == auth.token_id,
            }
            for t in rows
        ]}

    @app.post("/api/v1/tokens", tags=["tokens"])
    async def tokens_create(
        body: dict, auth: AuthContext = Depends(require_write),
        session: AsyncSession = Depends(get_session),
    ):
        """Create an org API key; the plaintext is returned exactly once."""
        if auth.admin:
            raise HTTPException(400, "admin callers: use /api/v1/orgs/{id}/tokens")
        body = body or {}
        name = (body.get("name") or "").strip() or "api key"
        scopes = body.get("scopes", "read,write")
        if not set(scopes.split(",")).issubset({"read", "write"}):
            raise HTTPException(400, "scopes must be read and/or write")
        token = generate_token()
        row = await r.create_token(
            session, auth.org_id, hash_token(token), name=name,
            scopes=scopes, user_id=auth.user_id,
        )
        await r.add_audit(session, "token.created", actor=auth.token_id,
                          org_id=auth.org_id, target=row.id)
        await commit_or_500(session)
        return {
            "id": row.id, "name": row.name, "scopes": row.scopes,
            "api_token": token,
            "note": "store this key now; it is not retrievable later",
        }

    @app.delete("/api/v1/tokens/{token_id}", tags=["tokens"])
    async def tokens_revoke(
        token_id: str, auth: AuthContext = Depends(require_write),
        session: AsyncSession = Depends(get_session),
    ):
        """Revoke an org API key (revoking the current session logs you out)."""
        if auth.admin:
            raise HTTPException(400, "admin callers: use /api/v1/orgs/{id}/tokens")
        ok = await r.revoke_token(session, auth.org_id, token_id)
        if not ok:
            raise HTTPException(404, "token not found")
        await r.add_audit(session, "token.revoked", actor=auth.token_id,
                          org_id=auth.org_id, target=token_id)
        await commit_or_500(session)
        return {"revoked": True, "was_current": token_id == auth.token_id}

    # ---------------------------------------------------------------- skills

    @app.post("/api/v1/skills/ingest", tags=["skills"])
    async def skills_ingest(
        body: dict, auth: AuthContext = Depends(require_write),
        session: AsyncSession = Depends(get_session),
    ):
        source_ref = (body or {}).get("source_ref", "").strip()
        if not source_ref or "@" not in source_ref:
            raise HTTPException(400, "source_ref must look like owner/repo@ref")
        org_id = org_of(auth, body.get("org_id"))
        client = GitHubClient(token=settings.extra.get("github_token", ""))
        try:
            report = await ingest_repo(session, org_id, source_ref, client)
        except KeyError as e:
            raise HTTPException(404, f"repo not found: {e}") from e
        finally:
            await client.aclose()
        await commit_or_500(session)
        inc("skills_ingested", len(report.upserted))
        return {
            "source_ref": source_ref,
            "discovered": len(report.discovered),
            "upserted": len(report.upserted),
            "skills": report.upserted,
            "failed": report.failed,
        }

    @app.get("/api/v1/skills", tags=["skills"])
    async def skills_list(
        auth: AuthContext = Depends(require_auth), page: dict = Depends(page_params),
        org_id: str | None = None, active: bool | None = None,
        session: AsyncSession = Depends(get_session),
    ):
        target = org_of(auth, org_id)
        rows, total = await r.list_skills(
            session, target, active=active, **page
        )
        return {
            "skills": [_skill_row(s) for s in rows],
            "total": total, "limit": page["limit"], "offset": page["offset"],
        }

    @app.get("/api/v1/skills/{skill_id}", tags=["skills"])
    async def skill_detail(
        skill_id: str, auth: AuthContext = Depends(require_auth),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        skill = await r.get_skill(session, skill_id, org_of(auth, org_id))
        if not skill:
            raise HTTPException(404, "skill not found")
        return _skill_row(skill, detail=True)

    @app.patch("/api/v1/skills/{skill_id}", tags=["skills"])
    async def skill_update(
        skill_id: str, body: dict, auth: AuthContext = Depends(require_write),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        target = org_of(auth, org_id)
        skill = await r.get_skill(session, skill_id, target)
        if not skill:
            raise HTTPException(404, "skill not found")
        if "active" not in (body or {}):
            raise HTTPException(400, "only 'active' is patchable")
        ok = await r.set_skill_active(session, target, skill_id, bool(body["active"]))
        await commit_or_500(session)
        return {"ok": ok, "active": bool(body["active"])}

    @app.get("/api/v1/skills/{skill_id}/suites", tags=["suites"])
    async def skill_suites(
        skill_id: str, auth: AuthContext = Depends(require_auth),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        """Suites of one skill, newest version first (pending drafts first
        in practice: a draft always has the highest version)."""
        target = org_of(auth, org_id)
        skill = await r.get_skill(session, skill_id, target)
        if not skill:
            raise HTTPException(404, "skill not found")
        rows = await r.list_suites(session, target, skill_id)
        return {"suites": [_suite_row(s) for s in rows]}

    def _skill_row(s, detail: bool = False) -> dict:
        row = {
            "id": s.id, "name": s.name, "path": s.path,
            "source_ref": s.source_ref, "active": s.active,
            "created_at": iso(s.created_at), "updated_at": iso(s.updated_at),
            "has_evals": bool((s.meta_json or {}).get("bundled_evals")),
        }
        if detail:
            row["manifest_summary"] = (s.meta_json or {}).get("description", "")
            row["source_type"] = s.source_type
        return row

    # ---------------------------------------------------------------- suites

    @app.post("/api/v1/skills/{skill_id}/suite", tags=["suites"])
    async def draft_suite(
        skill_id: str, auth: AuthContext = Depends(require_write),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        target = org_of(auth, org_id)
        try:
            suite = await create_draft(session, target, skill_id)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        await commit_or_500(session)
        inc("suites_drafted")
        return _suite_row(suite)

    @app.get("/api/v1/suites/{suite_id}", tags=["suites"])
    async def suite_detail(
        suite_id: str, auth: AuthContext = Depends(require_auth),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        suite = await r.get_suite(session, suite_id, org_of(auth, org_id))
        if not suite:
            raise HTTPException(404, "suite not found")
        return _suite_row(suite, with_cases=True)

    @app.post("/api/v1/suites/{suite_id}/approve", tags=["suites"])
    async def approve_suite(
        suite_id: str, body: dict | None, auth: AuthContext = Depends(require_write),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        from ..m2_suite.approval import approve_suite as do_approve

        target = org_of(auth, org_id)
        approved_by = (body or {}).get("approved_by", "api")
        try:
            result = await do_approve(session, target, suite_id, approved_by)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        await commit_or_500(session)
        inc("suites_approved")
        return {
            "suite_id": suite_id, "status": result["suite"].status,
            "approved_at": iso(result["approved_at"]),
            "baseline_run": {"id": result["run"].id, "status": result["run"].status},
            "next": "baseline run queued; poll GET /runs/{id}",
        }

    def _suite_row(s, with_cases: bool = False) -> dict:
        row = {
            "id": s.id, "skill_id": s.skill_id, "version": s.version,
            "status": s.status, "created_at": iso(s.created_at),
            "approved_at": iso(s.approved_at), "case_count": len(s.cases or []),
        }
        if with_cases:
            row["cases"] = s.cases
        return row

    # ---------------------------------------------------------------- runs

    @app.post("/api/v1/runs", tags=["runs"])
    async def create_run(
        body: dict, auth: AuthContext = Depends(require_write),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        skill_id = (body or {}).get("skill_id", "")
        kind = (body or {}).get("kind", "manual")
        if kind not in ("manual", "canary", "pr_check"):
            raise HTTPException(400, "kind must be manual, canary or pr_check")
        target = org_of(auth, org_id)
        skill = await r.get_skill(session, skill_id, target)
        if not skill:
            raise HTTPException(404, "skill not found")
        suite = await r.latest_suite(session, skill_id, status="approved")
        if not suite:
            raise HTTPException(422, "skill has no approved suite; approve one first")
        run = await r.create_run(
            session, target, skill_id, suite.id, kind=kind, trigger="manual",
            model_id=body.get("model_id", "") or settings.default_model_id,
        )
        await r.enqueue_job(
            session, "run_suite", {"run_id": run.id, "org_id": target},
            dedupe_key=f"run:{run.id}",
        )
        await commit_or_500(session)
        inc("runs_enqueued")
        return {"run_id": run.id, "status": run.status, "kind": run.kind}

    @app.get("/api/v1/runs", tags=["runs"])
    async def runs_list(
        auth: AuthContext = Depends(require_auth), page: dict = Depends(page_params),
        org_id: str | None = None, skill_id: str | None = None,
        kind: str | None = None, status: str | None = None,
        session: AsyncSession = Depends(get_session),
    ):
        target = org_of(auth, org_id)
        rows, total = await r.list_runs(
            session, target, skill_id=skill_id, kind=kind, status=status, **page
        )
        return {
            "runs": [_run_row(x) for x in rows], "total": total,
            "limit": page["limit"], "offset": page["offset"],
        }

    @app.get("/api/v1/runs/{run_id}", tags=["runs"])
    async def run_detail(
        run_id: str, auth: AuthContext = Depends(require_auth),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        run = await r.get_run(session, run_id, org_of(auth, org_id))
        if not run:
            raise HTTPException(404, "run not found")
        return _run_row(run, detail=True)

    @app.get("/api/v1/runs/{run_id}/cases", tags=["runs"])
    async def run_cases(
        run_id: str, auth: AuthContext = Depends(require_auth),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        run = await r.get_run(session, run_id, org_of(auth, org_id))
        if not run:
            raise HTTPException(404, "run not found")
        rows = await r.list_case_results(session, run_id)
        return {"run_id": run_id, "cases": [
            {
                "case_id": c.case_id, "passed": c.passed,
                "passed_without_skill": c.passed_without_skill,
                "duration_ms": c.duration_ms,
                "excerpt": (c.output_excerpt or "")[:200],
            }
            for c in rows
        ]}

    def _run_row(x, detail: bool = False) -> dict:
        row = {
            "id": x.id, "skill_id": x.skill_id, "kind": x.kind, "status": x.status,
            "trigger": x.trigger, "model_id": x.model_id,
            "created_at": iso(x.created_at),
            "started_at": iso(x.started_at), "finished_at": iso(x.finished_at),
        }
        if detail:
            row["stats"] = x.stats
            row["error"] = x.error
            row["dimensions"] = (x.stats or {}).get("dimensions", {})
        return row

    # ---------------------------------------------------------------- drift

    @app.get("/api/v1/drift", tags=["drift"])
    async def drift_list(
        auth: AuthContext = Depends(require_auth), page: dict = Depends(page_params),
        org_id: str | None = None, skill_id: str | None = None,
        verdict: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        if verdict and verdict not in ("none", "minor", "major"):
            raise HTTPException(400, "verdict must be none, minor or major")
        target = org_of(auth, org_id)
        rows, total = await r.list_drift_evals(
            session, target, skill_id=skill_id, verdict=verdict, **page
        )
        return {"drift": [
            {
                "id": d.id, "skill_id": d.skill_id, "run_id": d.run_id,
                "verdict": d.verdict, "significant": d.significant,
                "strikes": d.strikes, "dimensions": d.dimensions,
                "created_at": iso(d.created_at),
            }
            for d in rows
        ], "total": total, "limit": page["limit"], "offset": page["offset"]}

    @app.get("/api/v1/matrix", tags=["drift"])
    async def matrix(
        auth: AuthContext = Depends(require_auth), org_id: str | None = None,
        limit: int = 500, session: AsyncSession = Depends(get_session),
    ):
        from ..m6_reporting.reports import compatibility_matrix as build_matrix

        return await build_matrix(session, org_of(auth, org_id), limit=min(limit, 1000))

    # ---------------------------------------------------------------- reports

    @app.get("/api/v1/reports", tags=["reports"])
    async def reports_list(
        auth: AuthContext = Depends(require_auth), page: dict = Depends(page_params),
        org_id: str | None = None, skill_id: str | None = None,
        session: AsyncSession = Depends(get_session),
    ):
        target = org_of(auth, org_id)
        rows, total = await r.list_reports(session, target, skill_id=skill_id, **page)
        return {"reports": [
            {
                "id": x.id, "skill_id": x.skill_id, "run_id": x.run_id,
                "kind": x.kind, "badge_state": x.badge_state,
                "created_at": iso(x.created_at), "signature": x.signature[:16] + "...",
            }
            for x in rows
        ], "total": total, "limit": page["limit"], "offset": page["offset"]}

    @app.get("/api/v1/reports/{report_id}", tags=["reports"])
    async def report_detail(
        report_id: str, auth: AuthContext = Depends(require_auth),
        org_id: str | None = None, format: str = "json",
        session: AsyncSession = Depends(get_session),
    ):
        report = await r.get_report(session, report_id, org_of(auth, org_id))
        if not report:
            raise HTTPException(404, "report not found")
        if format == "markdown":
            from ..m6_reporting.render import render_markdown

            return PlainTextResponse(render_markdown(report.payload))
        return {
            "id": report.id, "skill_id": report.skill_id, "run_id": report.run_id,
            "kind": report.kind, "badge_state": report.badge_state,
            "signature": report.signature, "created_at": iso(report.created_at),
            "payload": report.payload,
        }

    @app.get("/api/v1/reports/{report_id}/badge.svg", tags=["reports"],
             response_class=Response)
    async def report_badge(
        report_id: str, auth: AuthContext = Depends(require_auth),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        report = await r.get_report(session, report_id, org_of(auth, org_id))
        if not report:
            raise HTTPException(404, "report not found")
        from ..m6_reporting.badges import badge_svg, verify_attestation

        payload = {k: v for k, v in report.payload.items() if k != "signature"}
        if not verify_attestation(payload, settings.secret_key.get_secret_value(),
                                  report.signature):
            raise HTTPException(500, "report signature invalid")
        return Response(
            content=badge_svg(report.badge_state),
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=300"},
        )

    # ---------------------------------------------------------------- watch

    @app.get("/api/v1/watch/releases", tags=["watch"])
    async def watch_releases(
        auth: AuthContext = Depends(require_auth), limit: int = 50,
        session: AsyncSession = Depends(get_session),
    ):
        rows = await r.list_releases(session, limit=min(limit, 200))
        return {"releases": [
            {
                "id": x.id, "provider": x.provider, "model_id": x.model_id,
                "version": x.version, "released_at": iso(x.released_at),
            }
            for x in rows
        ]}

    @app.get("/api/v1/watch/triggers", tags=["watch"])
    async def watch_triggers(
        auth: AuthContext = Depends(require_auth), org_id: str | None = None,
        status: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        target = org_of(auth, org_id)
        rows = await r.list_triggers(session, target, status=status)
        return {"triggers": [
            {
                "id": t.id, "status": t.status, "sla_due_at": iso(t.sla_due_at),
                "model_release_id": t.model_release_id,
                "created_at": iso(t.created_at), "fired_at": iso(t.fired_at),
            }
            for t in rows
        ]}

    @app.post("/api/v1/watch/simulate-release", tags=["watch"])
    async def simulate_release(
        body: dict, _: None = Depends(require_admin),
        session: AsyncSession = Depends(get_session),
    ):
        """Test/demo seam: inject a release through the real M4 pipeline."""
        from ..m4_watch.detector import process_releases
        from ..m4_watch.feeds import Release

        required = ("provider", "model_id", "version")
        if not all(body.get(k) for k in required):
            raise HTTPException(400, f"required: {required}")
        release = Release(
            provider=body["provider"], model_id=body["model_id"],
            version=body["version"], released_at=float(body.get("released_at", now())),
            notes=body.get("notes", {}),
        )
        summary = await process_releases(session, [release], body.get("sla_hours"))
        await commit_or_500(session)
        return summary

    @app.post("/api/v1/watch/sla/monitor", tags=["watch"])
    async def sla_monitor(
        _: None = Depends(require_admin), session: AsyncSession = Depends(get_session),
    ):
        from ..m4_watch.detector import monitor_sla

        breaches = await monitor_sla(session, now())
        await commit_or_500(session)
        return {"breaches": breaches}

    # ---------------------------------------------------------------- keys

    @app.post("/api/v1/keys", tags=["keys"])
    async def store_key(
        body: dict, auth: AuthContext = Depends(require_write),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        key = (body or {}).get("api_key", "")
        provider = (body or {}).get("provider", settings.default_provider)
        label = (body or {}).get("label", "default")
        if not key:
            raise HTTPException(400, "api_key is required")
        vault = make_vault()
        await r.store_model_key(
            session, org_of(auth, org_id), label, provider, vault.encrypt(key)
        )
        await commit_or_500(session)
        inc("keys_stored")
        return {"stored": True, "provider": provider, "label": label}

    # ---------------------------------------------------------------- webhooks

    @app.post("/api/v1/webhooks", tags=["webhooks"])
    async def create_webhook(
        body: dict, auth: AuthContext = Depends(require_write),
        org_id: str | None = None, session: AsyncSession = Depends(get_session),
    ):
        url = (body or {}).get("url", "").strip()
        events = (body or {}).get("events", ["drift.alert", "model_update.detected"])
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, "url must be http(s)")
        import secrets as _secrets

        secret = _secrets.token_hex(16)
        hook = await r.create_webhook(session, org_of(auth, org_id), url, secret, events)
        await commit_or_500(session)
        return {
            "id": hook.id, "url": hook.url, "events": hook.events,
            "secret": secret,
            "note": "verify deliveries with X-DriftWatch-Signature (HMAC-SHA256)",
        }

    @app.get("/api/v1/webhooks", tags=["webhooks"])
    async def list_webhooks(
        auth: AuthContext = Depends(require_auth), org_id: str | None = None,
        session: AsyncSession = Depends(get_session),
    ):
        hooks = await r.list_webhooks(session, org_of(auth, org_id))
        return {"webhooks": [
            {"id": h.id, "url": h.url, "events": h.events, "active": h.active}
            for h in hooks
        ]}

    return app


def get_app() -> FastAPI:
    """Default app for ASGI servers (uvicorn driftwatch.m7_control.api:get_app)."""
    return create_app()
