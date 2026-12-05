"""Release feed ports (M4).

- ``StaticReleaseFeed``: fixed release list (dev, tests, deterministic demos).
- ``HttpReleaseFeed``: fetches a provider changelog JSON over HTTP
  (any endpoint returning a list of releases or {"releases": [...]}) -
  the production seam for real provider feeds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import httpx

from ..config import get_settings


@dataclass(frozen=True)
class Release:
    provider: str
    model_id: str
    version: str
    released_at: float
    notes: dict | None = None


@runtime_checkable
class ReleaseFeedPort(Protocol):
    async def poll(self) -> list[Release]: ...


class StaticReleaseFeed:
    """Deterministic feed for tests/demos: returns exactly its list, once."""

    def __init__(self, releases: list[Release]):
        self.releases = releases
        self.calls = 0

    async def poll(self) -> list[Release]:
        self.calls += 1
        return list(self.releases)


class HttpReleaseFeed:
    """Production feed: GET an endpoint, map items to Releases.

    Expected item shape (tolerant)::

        {"provider": "anthropic", "model_id": "claude-4-7",
         "version": "2026-12-01", "released_at": 1795000000.0, "notes": {...}}

    ``released_at`` falls back to "now" when missing/unparsable.
    """

    def __init__(self, url: str, timeout: float = 15.0, token: str = ""):
        self.url = url
        self._timeout = timeout
        self._token = token

    async def poll(self) -> list[Release]:
        headers = {"User-Agent": "driftwatch/0.1"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(self.url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        items = data.get("releases", data) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError(f"feed {self.url}: expected a list of releases")
        releases: list[Release] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            releases.append(
                Release(
                    provider=str(item.get("provider", "")),
                    model_id=str(item.get("model_id", "")),
                    version=str(item.get("version", "")),
                    released_at=float(item.get("released_at") or 0.0),
                    notes=item.get("notes") if isinstance(item.get("notes"), dict) else {},
                )
            )
        return [r for r in releases if r.provider and r.model_id and r.version]


def make_feed() -> ReleaseFeedPort:
    settings = get_settings()
    if settings.feed_backend == "http":
        url = settings.extra.get("feed_url", "")
        if not url:
            raise ValueError("DW_FEED_BACKEND=http requires DW_EXTRA_FEED_URL")
        return HttpReleaseFeed(url, token=settings.extra.get("feed_token", ""))
    return StaticReleaseFeed([])
