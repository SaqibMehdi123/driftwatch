"""Badges and signed attestations (M6).

- ``badge_svg``: dependency-free badge rendering (pass/warn/fail/unknown).
- ``make_attestation``: HMAC-SHA256 signature over the canonical JSON of a
  payload (sorted keys, no whitespace) - tamper-evident and verifiable by
  anyone holding the (rotatable) badge signing secret.
"""

from __future__ import annotations

import hashlib
import hmac
import json

from ..domain.types import BadgeState

BADGE_COLORS = {
    BadgeState.PASS.value: "#2d7ab3",
    BadgeState.WARN.value: "#c99700",
    BadgeState.FAIL.value: "#b3452d",
    BadgeState.UNKNOWN.value: "#5a7a96",
}

BADGE_LABELS = {
    BadgeState.PASS.value: "verified",
    BadgeState.WARN.value: "drift: minor",
    BadgeState.FAIL.value: "drift: major",
    BadgeState.UNKNOWN.value: "unknown",
}


def canonical_json(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def make_attestation(payload: dict, secret: str) -> str:
    """HMAC-SHA256 hex signature of the canonical JSON."""
    if not secret:
        raise ValueError("badge signing secret must not be empty")
    return hmac.new(
        secret.encode(), canonical_json(payload).encode(), hashlib.sha256
    ).hexdigest()


def verify_attestation(payload: dict, secret: str, signature: str) -> bool:
    expected = make_attestation(payload, secret)
    return hmac.compare_digest(expected, signature or "")


def badge_svg(state: str, label: str = "driftwatch") -> str:
    """Render a flat two-segment badge SVG (deterministic, no deps)."""
    state = state if state in BADGE_COLORS else BadgeState.UNKNOWN.value
    color = BADGE_COLORS[state]
    text = BADGE_LABELS[state]
    # measure: ~7.2px per char at 12px DejaVu Sans, +16px padding both texts
    left_w = int(len(label) * 7.2) + 20
    right_w = int(len(text) * 7.2) + 20
    width = left_w + right_w
    left_text = svg_text(left_w // 2, label)
    right_text = svg_text(left_w + right_w // 2, text)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="20" '
        f'role="img" aria-label="{label}: {text}">'
        f'<rect width="{left_w}" height="20" rx="3" fill="#142840"/>'
        f'<rect x="{left_w}" width="{right_w}" height="20" rx="3" fill="{color}"/>'
        f"{left_text}{right_text}</svg>"
    )


def svg_text(x: int, content: str) -> str:
    return (
        f'<text x="{x}" y="14" font-family="DejaVu Sans,Verdana,sans-serif" '
        f'font-size="11" fill="#ffffff" text-anchor="middle">{content}</text>'
    )
