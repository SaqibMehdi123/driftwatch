"""Drift metrics (M5): per-dimension deltas + statistical significance.

Significance model (deliberately conservative and cheap):
- The z-test runs on PAIRED case outcomes (baseline vs current, same case ids)
  using a pooled two-proportion z-test; small suites cannot manufacture
  significance from 1-2 flips.
- With fewer than ``min_cases_for_ztest`` paired cases the z-test is reported
  as not significant; the engine then requires a larger raw drop to alert.
"""

from __future__ import annotations

import math

from ..domain.types import DIMENSIONS


def dimension_deltas(baseline: dict, current: dict) -> dict:
    """Per-dimension delta = current - baseline (negative = drift down).

    Returns {"<dim>": {"baseline": x, "current": y, "delta": d}} for every
    dimension present in either input.
    """
    out: dict = {}
    for dim in DIMENSIONS:
        b = _num(baseline.get(dim))
        c = _num(current.get(dim))
        if b is None and c is None:
            continue
        out[dim] = {
            "baseline": b,
            "current": c,
            "delta": (c - b) if (b is not None and c is not None) else None,
        }
    return out


def _num(x) -> float | None:
    if x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pass_rate_ztest(
    baseline_pairs: list[tuple[bool, bool]],
    alpha: float = 0.05,
) -> dict:
    """Two-proportion z-test on paired outcomes.

    ``baseline_pairs``: [(baseline_passed, current_passed), ...] per case id.
    Returns {"z", "p_value", "significant", "n"}; conservative for small n.
    """
    n = len(baseline_pairs)
    if n == 0:
        return {"z": 0.0, "p_value": 1.0, "significant": False, "n": 0}
    x1 = sum(1 for b, _ in baseline_pairs if b)
    x2 = sum(1 for _, c in baseline_pairs if c)
    p1, p2 = x1 / n, x2 / n
    p_pool = (x1 + x2) / (2 * n)
    if p_pool in (0.0, 1.0):
        # all-pass/all-fail both sides: no measurable difference
        same = (x1 == x2)
        return {"z": 0.0, "p_value": 1.0 if same else 0.0,
                "significant": not same, "n": n}
    se = math.sqrt(p_pool * (1 - p_pool) * 2 / n)
    z = (p2 - p1) / se if se > 0 else 0.0
    p_value = _two_sided_p(z)
    return {
        "z": round(z, 4),
        "p_value": round(p_value, 4),
        "significant": p_value < alpha,
        "n": n,
    }


def significance(
    baseline_pairs: list[tuple[bool, bool]],
    min_pairs: int,
    alpha: float = 0.05,
) -> dict:
    """Significance gate honoring the small-sample floor."""
    if len(baseline_pairs) < max(1, min_pairs):
        return {
            "z": 0.0,
            "p_value": 1.0,
            "significant": False,
            "n": len(baseline_pairs),
            "note": "below_min_pairs",
        }
    return pass_rate_ztest(baseline_pairs, alpha)


def _two_sided_p(z: float) -> float:
    """Standard normal two-sided p-value (erf-based)."""
    return math.erfc(abs(z) / math.sqrt(2.0))
