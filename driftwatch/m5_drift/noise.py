"""Noise control (M5): flake suppression from recent case history.

A case that fails in the current run but passed in most recent runs is a
suspected flake: it is flagged in the drift payload and excluded from the
alert's failing-case list (it stays in the raw results - no data is hidden).
"""

from __future__ import annotations

from collections import defaultdict

from ..db import repo as r


async def recent_case_history(
    s, run_id: str, skill_id: str, limit: int = 3
) -> dict[str, list[bool]]:
    """Case-id -> [passed?] for the up-to-N most recent SUCCEEDED runs of the
    skill BEFORE the current run (newest first)."""
    run = await r.get_run(s, run_id)
    if not run:
        return {}
    prior_ids = await r.list_recent_run_ids(
        s, skill_id, before_ts=run.created_at, limit=limit
    )
    history: dict[str, list[bool]] = defaultdict(list)
    for prior_id in prior_ids:
        rows = await r.list_case_results(s, prior_id)
        for row in rows:
            history[row.case_id].append(bool(row.passed))
    return dict(history)


def flaky_case_ids(history: dict[str, list[bool]], current: dict[str, bool]) -> set[str]:
    """Cases failing now with a strong recent pass majority -> suspected flakes."""
    flakes: set[str] = set()
    for case_id, outcomes in history.items():
        if case_id not in current or current[case_id]:
            continue
        recent = outcomes[:4]
        if len(recent) >= 2 and sum(1 for o in recent if o) / len(recent) >= 0.6:
            flakes.add(case_id)
    return flakes
