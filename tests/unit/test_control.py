"""Unit tests - M7: auth, rate limiting, events, config."""

import pytest

from driftwatch.config import Settings, get_settings
from driftwatch.db import repo as r
from driftwatch.m7_control.auth import (
    generate_token,
    has_scope,
    hash_token,
    scopes_from_string,
    verify_token_format,
)
from driftwatch.m7_control.events import EventSink, drain_outbox, sign_payload
from driftwatch.m7_control.ratelimit import RateLimiter, RateLimitExceeded


class TestTokens:
    def test_generate_format(self):
        token = generate_token()
        assert verify_token_format(token)
        assert token.startswith("dwt_")

    def test_format_rejects_bad(self):
        assert not verify_token_format("dwt_")
        assert not verify_token_format("dwt_zzzz")  # non-hex
        assert not verify_token_format("api_1234")
        assert not verify_token_format("dwt_" + "g" * 32)

    def test_hash_deterministic_and_peppered(self):
        t = generate_token()
        assert hash_token(t, pepper="p") == hash_token(t, pepper="p")
        assert hash_token(t, pepper="p1") != hash_token(t, pepper="p2")

    def test_scopes(self):
        assert scopes_from_string("read, write") == {"read", "write"}
        assert has_scope("read,write", "write")
        assert not has_scope("read", "write")


class TestRateLimiter:
    async def test_within_limit(self, session, org):
        token = await r.create_token(session, org.id, "h" * 64)
        await session.commit()
        limiter = RateLimiter(read_per_min=5, write_per_min=5)
        for i in range(5):
            await limiter.check(session, token.id, write=False, when=1000.0 + i)
        with pytest.raises(RateLimitExceeded):
            await limiter.check(session, token.id, write=False, when=1000.5)

    async def test_window_resets(self, session, org):
        token = await r.create_token(session, org.id, "h" * 64)
        await session.commit()
        limiter = RateLimiter(read_per_min=2, write_per_min=2)
        await limiter.check(session, token.id, write=False, when=60.0)
        await limiter.check(session, token.id, write=False, when=61.0)
        with pytest.raises(RateLimitExceeded):
            await limiter.check(session, token.id, write=False, when=62.0)
        # new window
        await limiter.check(session, token.id, write=False, when=120.0)

    async def test_write_limit_separate(self, session, org):
        token = await r.create_token(session, org.id, "h" * 64)
        await session.commit()
        limiter = RateLimiter(read_per_min=100, write_per_min=2)
        await limiter.check(session, token.id, write=True, when=100.0)
        await limiter.check(session, token.id, write=True, when=101.0)
        with pytest.raises(RateLimitExceeded):
            await limiter.check(session, token.id, write=True, when=102.0)

    async def test_concurrent_requests_same_window(self, session, org):
        import asyncio

        token = await r.create_token(session, org.id, "h" * 64)
        await session.commit()
        limiter = RateLimiter(read_per_min=10, write_per_min=10)

        async def hit(i):
            await limiter.check(session, token.id, write=False, when=1000.0 + i * 0.1)

        results = await asyncio.gather(*[hit(i) for i in range(10)], return_exceptions=True)
        blocked = [e for e in results if isinstance(e, RateLimitExceeded)]
        assert len(blocked) == 0  # exactly at limit, all allowed

    async def test_cleanup_expired(self, session, org):
        token = await r.create_token(session, org.id, "h" * 64)
        await session.commit()
        await r.consume_rate_limit(session, token.id, 100.0, 5)
        assert await r.cleanup_rate_limits(session, when=300.0) == 1


class TestEvents:
    def test_sign_payload(self):
        sig = sign_payload(b"body", "secret")
        assert len(sig) == 64
        assert sig != sign_payload(b"body2", "secret")

    async def test_drain_delivers_to_webhook(self, session, org):
        import httpx

        received = []

        def handler(request: httpx.Request) -> httpx.Response:
            received.append({
                "url": str(request.url),
                "body": request.content,
                "sig": request.headers.get("X-DriftWatch-Signature"),
                "event": request.headers.get("X-DriftWatch-Event"),
            })
            return httpx.Response(200)

        await r.create_webhook(session, org.id, "https://hooks.test/one", "whsec-1",
                               ["drift.alert"])
        await r.create_event(session, org.id, "drift.alert", {"skill": "s1"})
        await r.create_event(session, org.id, "report.created", {"x": 1})  # no match
        await session.commit()

        sink = EventSink(transport=httpx.MockTransport(handler))
        delivered = await drain_outbox(session, sink)
        await session.commit()

        # both events processed; the unmatched one has no subscribers, so it
        # is marked delivered with zero HTTP calls (correct outbox semantics)
        assert delivered == 2
        assert len(received) == 1
        assert received[0]["url"].endswith("/one")
        assert received[0]["event"] == "drift.alert"
        assert received[0]["sig"] == sign_payload(received[0]["body"], "whsec-1")
        assert await r.undelivered_events(session) == []

    async def test_delivery_failure_marks_error(self, session, org):
        import httpx

        def handler(request):
            return httpx.Response(500)

        await r.create_webhook(session, org.id, "https://hooks.test/bad", "whsec",
                               ["drift.alert"])
        await r.create_event(session, org.id, "drift.alert", {})
        await session.commit()
        sink = EventSink(transport=httpx.MockTransport(handler))
        assert await drain_outbox(session, sink) == 0
        await session.commit()
        pending = await r.undelivered_events(session)
        assert len(pending) == 1
        assert pending[0].delivery_error == "delivery_failed"


class TestConfig:
    def test_env_overrides(self, monkeypatch):
        monkeypatch.setenv("DW_DATABASE_URL", "sqlite+aiosqlite:///x.db")
        monkeypatch.setenv("DW_RATE_LIMIT_PER_MINUTE", "77")
        s = Settings()
        assert s.database_url == "sqlite+aiosqlite:///x.db"
        assert s.rate_limit_per_minute == 77

    def test_safe_dict_masks_secrets(self):
        s = Settings(secret_key="topsecret", admin_api_key="adminsecret")
        d = s.safe_dict()
        assert d["secret_key"] == "***"
        assert d["admin_api_key"] == "***"
        assert "topsecret" not in str(d)

    def test_is_sqlite(self):
        assert Settings(database_url="sqlite+aiosqlite:///a.db").is_sqlite
        assert not Settings(
            database_url="postgresql+asyncpg://u:p@h/db"
        ).is_sqlite

    def test_cached_settings(self, settings):
        assert get_settings() is settings
