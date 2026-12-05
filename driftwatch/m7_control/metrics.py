"""Operational metrics (M7): in-process counters + /metrics text endpoint."""

from __future__ import annotations

import threading
from collections import defaultdict

_counters: dict[str, int] = defaultdict(int)
_lock = threading.Lock()


def inc(name: str, amount: int = 1) -> None:
    with _lock:
        _counters[name] += amount


def snapshot() -> dict[str, int]:
    with _lock:
        return dict(_counters)


def render_prometheus(extra: dict[str, int] | None = None) -> str:
    """Render counters (plus live DB stats) as Prometheus text format."""
    lines: list[str] = []
    for name, value in sorted({**snapshot(), **(extra or {})}.items()):
        metric = "driftwatch_" + name.replace(".", "_").replace("-", "_")
        lines.append(f"# TYPE {metric} counter")
        lines.append(f"{metric} {value}")
    return "\n".join(lines) + "\n"
