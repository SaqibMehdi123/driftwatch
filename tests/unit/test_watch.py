"""Unit tests - M4: feeds, release processing, SLA monitoring."""

import pytest
from conftest import sample_repo

from driftwatch.db import repo as r
from driftwatch.domain.types import now
from driftwatch.m1_adapters.ingester import ingest_repo
from driftwatch.m2_suite.approval import approve_suite, create_draft
from driftwatch.m4_watch.detector import monitor_sla, process_releases
from driftwatch.m4_watch.feeds import HttpReleaseFeed, Release, StaticReleaseFeed


class TestFeeds:
    async def test_static_feed(self):
        feed = StaticReleaseFeed([Release("p", "m", "v", 1.0)])
        out = await feed.poll()
        assert len(out) == 1 and out[0].provider == "p"
        assert feed.calls == 1

    async def test_http_feed_list(self, monkeypatch):
        import httpx

        def handler(request):
            return httpx.Response(200, json=[
                {"provider": "anthropic", "model_id": "claude-4-7",
                 "version": "v1", "released_at": 1795000000.0},
            ])

        feed = HttpReleaseFeed("https://feed.test/releases")
        _use_transport(monkeypatch, httpx.MockTransport(handler))
        out = await feed.poll()
        assert out[0].model_id == "claude-4-7"
        assert out[0].released_at == 1795000000.0

    async def test_http_feed_wrapped(self, monkeypatch):
        import httpx

        def handler(request):
            return httpx.Response(200, json={"releases": [
                {"provider": "openai", "model_id": "gpt-6", "version": "1"},
            ]})

        feed = HttpReleaseFeed("https://feed.test/x")
        _use_transport(monkeypatch, httpx.MockTransport(handler))
        out = await feed.poll()
        assert out[0].provider == "openai"

    async def test_http_feed_invalid_shape(self, monkeypatch):
        import httpx

        def handler(request):
            return httpx.Response(200, json={"unexpected": True})

        feed = HttpReleaseFeed("https://feed.test/x")
        _use_transport(monkeypatch, httpx.MockTransport(handler))
        with pytest.raises(ValueError, match="list"):
            await feed.poll()


def _use_transport(monkeypatch, transport):
    import httpx

    original = httpx.AsyncClient

    def patched(*args, **kwargs):
        kwargs["transport"] = transport
        return original(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", patched)


async def _setup_org_with_skill(session, org, approved: bool = True):
    snap = sample_repo(skills=1)
    await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
    await session.commit()
    skills, _ = await r.list_skills(session, org.id)
    if approved:
        draft = await create_draft(session, org.id, skills[0].id)
        await approve_suite(session, org.id, draft.id, "t")
        await session.commit()
    return skills[0]


class TestProcessReleases:
    async def test_fanout_creates_triggers_and_runs(self, session, org):
        await _setup_org_with_skill(session, org)
        rel = Release("anthropic", "claude-4-7", "v1", now())
        summary = await process_releases(session, [rel])
        await session.commit()
        assert summary["new_releases"] == 1
        assert summary["triggers"] == 1
        assert summary["jobs"] == 1
        runs, _ = await r.list_runs(session, org.id, kind="update")
        assert len(runs) == 1
        assert runs[0].model_id == "claude-4-7"
        assert runs[0].model_release_id

    async def test_dedupe_on_reprocess(self, session, org):
        await _setup_org_with_skill(session, org)
        rel = Release("anthropic", "claude-4-7", "v1", now())
        first = await process_releases(session, [rel])
        second = await process_releases(session, [rel])
        await session.commit()
        assert first["new_releases"] == 1
        assert second["new_releases"] == 0
        runs, _ = await r.list_runs(session, org.id, kind="update")
        assert len(runs) == 1

    async def test_new_version_fans_out_again(self, session, org):
        await _setup_org_with_skill(session, org)
        await process_releases(session, [Release("anthropic", "claude-4-7", "v1", now())])
        await process_releases(session, [Release("anthropic", "claude-4-7", "v2", now())])
        await session.commit()
        runs, _ = await r.list_runs(session, org.id, kind="update")
        assert len(runs) == 2

    async def test_only_approved_suites_get_runs(self, session, org):
        await _setup_org_with_skill(session, org, approved=False)
        summary = await process_releases(
            session, [Release("anthropic", "m", "v", now())]
        )
        await session.commit()
        assert summary["jobs"] == 0
        assert summary["triggers"] == 1  # trigger still created (SLA bookkeeping)

    async def test_inactive_skill_skipped(self, session, org):
        skill = await _setup_org_with_skill(session, org)
        await r.set_skill_active(session, org.id, skill.id, False)
        await session.commit()
        summary = await process_releases(
            session, [Release("anthropic", "m", "v", now())]
        )
        assert summary["jobs"] == 0

    async def test_multiple_orgs_each_fan_out(self, session, org, settings):
        other = await r.create_org(session, "Other", "other")
        await _setup_org_with_skill(session, org)
        snap = sample_repo(skills=1)
        await ingest_repo(session, other.id, snap.ref, snap.as_fake_client())
        await session.commit()
        other_skills, _ = await r.list_skills(session, other.id)
        draft = await create_draft(session, other.id, other_skills[0].id)
        await approve_suite(session, other.id, draft.id, "t")
        await session.commit()

        summary = await process_releases(
            session, [Release("anthropic", "m", "v", now())]
        )
        await session.commit()
        assert summary["triggers"] == 2
        assert summary["jobs"] == 2


class TestSlaMonitor:
    async def test_breach_when_no_succeeded_run(self, session, org):
        await _setup_org_with_skill(session, org)
        rel = Release("anthropic", "m", "v", now())
        await process_releases(session, [rel], sla_hours=1.0)
        await session.commit()
        # SLA window closes 1h later, runs never executed
        breaches = await monitor_sla(session, when=now() + 7200)
        await session.commit()
        assert len(breaches) == 1
        assert breaches[0]["org_id"] == org.id
        assert breaches[0]["model_id"] == "m"
        events = await r.undelivered_events(session, limit=100)
        assert any(e.type == "sla.breached" for e in events)

    async def test_no_breach_when_within_sla(self, session, org):
        await _setup_org_with_skill(session, org)
        await process_releases(session, [Release("anthropic", "m", "v", now())],
                                sla_hours=48.0)
        await session.commit()
        assert await monitor_sla(session, now() + 60) == []

    async def test_no_breach_after_successful_run(self, session, org):
        await _setup_org_with_skill(session, org)
        await process_releases(session, [Release("anthropic", "m", "v", now())],
                                sla_hours=1.0)
        await session.commit()
        runs, _ = await r.list_runs(session, org.id, kind="update")
        await r.update_run(session, runs[0].id, status="succeeded")
        await session.commit()
        assert await monitor_sla(session, now() + 7200) == []
