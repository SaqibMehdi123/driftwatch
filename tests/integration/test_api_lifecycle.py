"""Integration test - API lifecycle through the ASGI app.

Covers: org provisioning, ingest, suite lifecycle, runs, drift, reports,
badges, matrix, watch endpoints, webhooks, keys, auth (401/403), tenant
isolation, rate limiting, pagination and the system endpoints.
"""

import pytest

from driftwatch.db import repo as r
from driftwatch.worker.service import tick_once

pytestmark = pytest.mark.integration

ADMIN = {"X-Admin-Key": "test-admin-key"}


class TestSystemEndpoints:
    async def test_health_ready_metrics(self, app_client):
        r1 = await app_client.get("/health")
        assert r1.status_code == 200 and r1.json()["status"] == "ok"
        r2 = await app_client.get("/ready")
        assert r2.status_code == 200 and r2.json()["ready"] is True
        r3 = await app_client.get("/metrics")
        assert r3.status_code == 200
        assert "driftwatch_route_calls" in r3.text


class TestOrgProvisioning:
    async def test_create_org_returns_token_once(self, app_client):
        resp = await app_client.post(
            "/api/v1/orgs", json={"name": "Acme", "slug": "acme"}, headers=ADMIN
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["api_token"].startswith("dwt_")
        assert body["slug"] == "acme"

    async def test_requires_admin_key(self, app_client):
        resp = await app_client.post("/api/v1/orgs", json={"name": "x", "slug": "y"})
        assert resp.status_code == 403

    async def test_duplicate_slug(self, app_client):
        await app_client.post("/api/v1/orgs", json={"name": "A", "slug": "dup"}, headers=ADMIN)
        resp = await app_client.post(
            "/api/v1/orgs", json={"name": "B", "slug": "dup"}, headers=ADMIN
        )
        assert resp.status_code == 409

    async def test_issue_token(self, app_client):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "T", "slug": "tk"}, headers=ADMIN
        )).json()
        resp = await app_client.post(
            f"/api/v1/orgs/{org['id']}/tokens",
            json={"name": "cli", "scopes": "read"}, headers=ADMIN,
        )
        assert resp.status_code == 200
        assert resp.json()["api_token"].startswith("dwt_")


class TestSkillLifecycle:
    async def _org_token(self, app_client):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "L", "slug": "l1"}, headers=ADMIN
        )).json()
        return org["id"], {"Authorization": f"Bearer {org['api_token']}"}

    async def test_full_lifecycle(self, app_client, fake_github):
        org_id, auth = await self._org_token(app_client)
        assert org_id

        # ingest
        resp = await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=auth,
        )
        assert resp.status_code == 200
        assert resp.json()["upserted"] == 2

        # list
        resp = await app_client.get("/api/v1/skills", headers=auth)
        assert resp.status_code == 200
        listing = resp.json()
        assert listing["total"] == 2 and len(listing["skills"]) == 2

        skill_id = listing["skills"][0]["id"]

        # detail + patch
        resp = await app_client.get(f"/api/v1/skills/{skill_id}", headers=auth)
        assert resp.status_code == 200
        resp = await app_client.patch(
            f"/api/v1/skills/{skill_id}", json={"active": False}, headers=auth
        )
        assert resp.status_code == 200
        await app_client.patch(f"/api/v1/skills/{skill_id}", json={"active": True}, headers=auth)

        # draft suite
        resp = await app_client.post(f"/api/v1/skills/{skill_id}/suite", headers=auth)
        assert resp.status_code == 200
        suite_id = resp.json()["id"]
        assert resp.json()["case_count"] == 8

        # suite detail
        resp = await app_client.get(f"/api/v1/suites/{suite_id}", headers=auth)
        assert resp.status_code == 200
        assert len(resp.json()["cases"]) == 8

        # approve -> baseline run queued
        resp = await app_client.post(
            f"/api/v1/suites/{suite_id}/approve",
            json={"approved_by": "tester"}, headers=auth,
        )
        assert resp.status_code == 200
        run_id = resp.json()["baseline_run"]["id"]

        # execute via worker tick (run + drift + report chain)
        db = app_client.app.state.db
        for _ in range(6):
            async with db.session() as s:
                if await r.queue_depth(s) == 0:
                    break
            await tick_once(db, "api-test")

        resp = await app_client.get(f"/api/v1/runs/{run_id}", headers=auth)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "succeeded"
        assert body["dimensions"]["correctness"] == 100.0

        # cases endpoint
        resp = await app_client.get(f"/api/v1/runs/{run_id}/cases", headers=auth)
        assert resp.status_code == 200
        assert len(resp.json()["cases"]) == 8

        # manual run
        resp = await app_client.post(
            "/api/v1/runs", json={"skill_id": skill_id, "kind": "manual"}, headers=auth
        )
        assert resp.status_code == 200
        run2 = resp.json()["run_id"]
        for _ in range(6):
            async with db.session() as s:
                if await r.queue_depth(s) == 0:
                    break
            await tick_once(db, "api-test")
        resp = await app_client.get(f"/api/v1/runs/{run2}", headers=auth)
        assert resp.json()["status"] == "succeeded"

        # drift + reports + badge
        resp = await app_client.get("/api/v1/drift", headers=auth)
        assert resp.status_code == 200
        assert resp.json()["total"] == 1
        drift = resp.json()["drift"][0]
        assert drift["verdict"] == "none"

        resp = await app_client.get("/api/v1/reports", headers=auth)
        assert resp.status_code == 200
        report_id = resp.json()["reports"][0]["id"]

        resp = await app_client.get(f"/api/v1/reports/{report_id}", headers=auth)
        assert resp.status_code == 200
        assert resp.json()["payload"]["verdict"] == "none"
        assert len(resp.json()["signature"]) == 64

        resp = await app_client.get(f"/api/v1/reports/{report_id}/badge.svg", headers=auth)
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("image/svg+xml")

        # markdown format
        resp = await app_client.get(
            f"/api/v1/reports/{report_id}", params={"format": "markdown"}, headers=auth
        )
        assert "# Drift Report" in resp.text

        # matrix
        resp = await app_client.get("/api/v1/matrix", headers=auth)
        assert resp.status_code == 200
        assert resp.json()["total"] == 2

    async def test_manual_run_requires_approved_suite(self, app_client, fake_github):
        _, auth = await self._org_token(app_client)
        await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=auth,
        )
        resp = await app_client.get("/api/v1/skills", headers=auth)
        skill_id = resp.json()["skills"][0]["id"]
        resp = await app_client.post(
            "/api/v1/runs", json={"skill_id": skill_id, "kind": "manual"}, headers=auth
        )
        assert resp.status_code == 422

    async def test_skill_suites_listing(self, app_client, fake_github):
        _, auth = await self._org_token(app_client)
        await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=auth,
        )
        skill_id = (await app_client.get("/api/v1/skills", headers=auth)).json()[
            "skills"
        ][0]["id"]

        # unknown skill -> 404
        resp = await app_client.get("/api/v1/skills/nope/suites", headers=auth)
        assert resp.status_code == 404

        # draft -> approve -> new draft leaves two suites, newest first
        s1 = (await app_client.post(
            f"/api/v1/skills/{skill_id}/suite", headers=auth
        )).json()
        await app_client.post(
            f"/api/v1/suites/{s1['id']}/approve", json={"approved_by": "t"}, headers=auth
        )
        s2 = (await app_client.post(
            f"/api/v1/skills/{skill_id}/suite", headers=auth
        )).json()

        resp = await app_client.get(f"/api/v1/skills/{skill_id}/suites", headers=auth)
        assert resp.status_code == 200
        rows = resp.json()["suites"]
        assert len(rows) == 2
        assert rows[0]["id"] == s2["id"] and rows[0]["status"] == "draft"
        assert rows[1]["id"] == s1["id"] and rows[1]["status"] == "approved"
        assert all(k in rows[0] for k in ("version", "case_count", "approved_at"))

    async def test_skill_suites_isolated_per_org(self, app_client, fake_github):
        a = (await app_client.post(
            "/api/v1/orgs", json={"name": "SA", "slug": "sa"}, headers=ADMIN
        )).json()
        b = (await app_client.post(
            "/api/v1/orgs", json={"name": "SB", "slug": "sb"}, headers=ADMIN
        )).json()
        auth_a = {"Authorization": f"Bearer {a['api_token']}"}
        auth_b = {"Authorization": f"Bearer {b['api_token']}"}
        await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=auth_a,
        )
        skill = (await app_client.get("/api/v1/skills", headers=auth_a)).json()[
            "skills"
        ][0]
        # org B cannot enumerate org A's suites
        resp = await app_client.get(
            f"/api/v1/skills/{skill['id']}/suites", headers=auth_b
        )
        assert resp.status_code == 404


class TestAuthAndIsolation:
    async def _two_orgs(self, app_client):
        a = (await app_client.post(
            "/api/v1/orgs", json={"name": "A", "slug": "org-a"}, headers=ADMIN
        )).json()
        b = (await app_client.post(
            "/api/v1/orgs", json={"name": "B", "slug": "org-b"}, headers=ADMIN
        )).json()
        return a, b

    async def test_missing_token_401(self, app_client):
        resp = await app_client.get("/api/v1/skills")
        assert resp.status_code == 401

    async def test_invalid_token_401(self, app_client):
        resp = await app_client.get(
            "/api/v1/skills", headers={"Authorization": "Bearer dwt_" + "f" * 32}
        )
        assert resp.status_code == 401

    async def test_cross_org_isolation(self, app_client, fake_github):
        a, b = await self._two_orgs(app_client)
        auth_a = {"Authorization": f"Bearer {a['api_token']}"}
        auth_b = {"Authorization": f"Bearer {b['api_token']}"}
        await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=auth_a,
        )
        # org B sees nothing
        resp = await app_client.get("/api/v1/skills", headers=auth_b)
        assert resp.json()["total"] == 0
        # org B cannot read org A's skill
        skill = (await app_client.get("/api/v1/skills", headers=auth_a)).json()["skills"][0]
        resp = await app_client.get(f"/api/v1/skills/{skill['id']}", headers=auth_b)
        assert resp.status_code == 404

    async def test_read_only_token_cannot_write(self, app_client, fake_github):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "RO", "slug": "ro"}, headers=ADMIN
        )).json()
        resp = await app_client.post(
            f"/api/v1/orgs/{org['id']}/tokens",
            json={"name": "reader", "scopes": "read"}, headers=ADMIN,
        )
        read_auth = {"Authorization": f"Bearer {resp.json()['api_token']}"}
        resp = await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=read_auth,
        )
        assert resp.status_code == 403

    async def test_rate_limit_429(self, app_client, db):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "RL", "slug": "rl"}, headers=ADMIN
        )).json()
        app_client.app.state.rate_limiter.read_per_min = 5
        auth = {"Authorization": f"Bearer {org['api_token']}"}
        codes = []
        for _ in range(8):
            resp = await app_client.get("/api/v1/skills", headers=auth)
            codes.append(resp.status_code)
        assert 429 in codes
        assert codes.count(200) == 5

    async def test_pagination(self, app_client, fake_github):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "PG", "slug": "pg"}, headers=ADMIN
        )).json()
        auth = {"Authorization": f"Bearer {org['api_token']}"}
        await app_client.post(
            "/api/v1/skills/ingest",
            json={"source_ref": "acme/skills@main"}, headers=auth,
        )
        page1 = (await app_client.get(
            "/api/v1/skills", params={"limit": 1}, headers=auth
        )).json()
        assert len(page1["skills"]) == 1 and page1["total"] == 2
        page2 = (await app_client.get(
            "/api/v1/skills", params={"limit": 1, "offset": 1}, headers=auth
        )).json()
        assert page2["skills"][0]["id"] != page1["skills"][0]["id"]


class TestWatchAndOps:
    async def test_watch_endpoints_and_simulate_release(self, app_client, settings):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "W", "slug": "w"}, headers=ADMIN
        )).json()
        auth = {"Authorization": f"Bearer {org['api_token']}"}

        # simulate a release through the real M4 pipeline
        resp = await app_client.post(
            "/api/v1/watch/simulate-release",
            json={"provider": "anthropic", "model_id": "claude-4-9",
                  "version": "2026-12-01"},
            headers=ADMIN,
        )
        assert resp.status_code == 200
        assert resp.json()["new_releases"] == 1

        # releases + triggers visible
        resp = await app_client.get("/api/v1/watch/releases", headers=auth)
        assert any(
            x["model_id"] == "claude-4-9" for x in resp.json()["releases"]
        )
        resp = await app_client.get("/api/v1/watch/triggers", headers=auth)
        assert len(resp.json()["triggers"]) == 1

        # SLA monitor marks the un-executed trigger breached once overdue
        async with app_client.app.state.db.session() as s:
            trig = resp.json()["triggers"][0]
            from driftwatch.db import models as m

            row = (await s.execute(
                __import__("sqlalchemy").select(m.Trigger).where(
                    m.Trigger.id == trig["id"])
            )).scalar_one()
            row.sla_due_at -= 400000  # force far overdue (SLA default is 48h)
            await s.commit()

        resp = await app_client.post("/api/v1/watch/sla/monitor", headers=ADMIN)
        assert resp.status_code == 200
        assert len(resp.json()["breaches"]) == 1

    async def test_simulate_release_requires_admin(self, app_client):
        resp = await app_client.post(
            "/api/v1/watch/simulate-release",
            json={"provider": "x", "model_id": "y", "version": "z"},
        )
        assert resp.status_code in (401, 403)

    async def test_webhooks_crud_and_keys(self, app_client):
        org = (await app_client.post(
            "/api/v1/orgs", json={"name": "WH", "slug": "wh"}, headers=ADMIN
        )).json()
        auth = {"Authorization": f"Bearer {org['api_token']}"}
        resp = await app_client.post(
            "/api/v1/webhooks",
            json={"url": "https://hooks.test/drift", "events": ["drift.alert"]},
            headers=auth,
        )
        assert resp.status_code == 200
        assert resp.json()["secret"]

        resp = await app_client.get("/api/v1/webhooks", headers=auth)
        assert len(resp.json()["webhooks"]) == 1

        resp = await app_client.post(
            "/api/v1/keys",
            json={"provider": "anthropic", "api_key": "sk-live-xyz"},
            headers=auth,
        )
        assert resp.status_code == 200
        # key material never echoed back
        assert "sk-live-xyz" not in resp.text

    async def test_admin_stats(self, app_client):
        resp = await app_client.get("/api/v1/admin/stats", headers=ADMIN)
        assert resp.status_code == 200
        body = resp.json()
        assert {"orgs", "skills", "runs_total", "jobs_queued"} <= set(body)
