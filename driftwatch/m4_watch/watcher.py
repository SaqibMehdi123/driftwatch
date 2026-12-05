"""Watcher service loop (M4).

Runs inside the worker as a periodic job (``watch_feeds``), so the watch
layer needs no dedicated process: polling cadence is queue-driven, every
``feed_interval_s`` seconds, with the same retry/dead-letter semantics as
every other job.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import repo as r
from ..domain.types import now
from .detector import monitor_sla, process_releases
from .feeds import make_feed


async def watch_once(s: AsyncSession) -> dict:
    """One watch cycle: poll feed, process releases, monitor SLA, reschedule."""
    settings = get_settings()
    feed = make_feed()
    releases = await feed.poll()
    summary = await process_releases(s, releases)
    breaches = await monitor_sla(s, now())
    # self-reschedule the next cycle (dedupe by interval window)
    window = int(now() // settings.feed_interval_s) + 1
    await r.enqueue_job(
        s,
        "watch_feeds",
        {},
        run_at=window * settings.feed_interval_s,
        dedupe_key=f"watch:{window}",
    )
    return {**summary, "breaches": breaches}
