"""Event delivery (M7): outbox -> webhooks (+ optional Slack sink).

Outbox pattern guarantees: state changes commit with their events; delivery
happens after commit, asynchronously, with retries and signed payloads.
Webhook requests carry ``X-DriftWatch-Signature`` (HMAC-SHA256 of the body).
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json

import httpx

from ..config import get_settings
from ..db import repo as r
from ..log import bind_logger

log = bind_logger(__name__, module="events")

WEBHOOK_TIMEOUT_S = 10.0


def sign_payload(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class EventSink:
    """Delivers outbox events to org webhooks; optional Slack mirror.

    ``transport`` (httpx.MockTransport) is injectable for tests.
    """

    def __init__(self, slack_webhook_url: str = "", transport=None):
        self.slack_url = slack_webhook_url
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        if self._transport is not None:
            return httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT_S, transport=self._transport)
        return httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT_S)

    async def deliver_event(
        self, s: r.AsyncSession, event: r.m.Event
    ) -> bool:
        hooks = await r.list_webhooks_for_event(s, event.org_id, event.type)
        body = json.dumps(
            {"id": event.id, "type": event.type, "payload": event.payload},
            sort_keys=True,
        ).encode()
        ok_any = True
        async with self._client() as client:
            for hook in hooks:
                try:
                    resp = await client.post(
                        hook.url,
                        content=body,
                        headers={
                            "Content-Type": "application/json",
                            "X-DriftWatch-Signature": sign_payload(body, hook.secret),
                            "X-DriftWatch-Event": event.type,
                        },
                    )
                    if resp.status_code >= 400:
                        ok_any = False
                except httpx.HTTPError:
                    ok_any = False
            if self.slack_url:
                with contextlib.suppress(httpx.HTTPError):  # mirror is best-effort
                    await client.post(
                        self.slack_url,
                        json={
                            "text": f"[driftwatch] {event.type}: "
                            f"{json.dumps(event.payload)[:400]}"
                        },
                    )
        return ok_any


async def drain_outbox(s: r.AsyncSession, sink: EventSink | None = None,
                       limit: int = 100) -> int:
    """Deliver undelivered events; returns the number delivered."""
    sink = sink or EventSink(
        slack_webhook_url=get_settings().extra.get("slack_webhook_url", "")
    )
    events = await r.undelivered_events(s, limit=limit)
    delivered = 0
    for event in events:
        ok = await sink.deliver_event(s, event)
        await r.mark_event_delivered(
            s, event.id, error=None if ok else "delivery_failed"
        )
        if ok:
            delivered += 1
    if events:
        log.info("outbox drained", extra_fields={
            "attempted": len(events), "delivered": delivered
        })
    return delivered
