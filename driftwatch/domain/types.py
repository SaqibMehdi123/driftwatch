"""Core domain types shared by every module.

Timestamps are stored as epoch floats (seconds, UTC) throughout the system:
unambiguous across SQLite/Postgres, sortable, and comparable in SQL on both
dialects without timezone pitfalls.
"""

from __future__ import annotations

import math
import time
import uuid
from enum import Enum
from typing import Any, ClassVar, Literal

# ---------------------------------------------------------------- utilities


def now() -> float:
    """Current UTC epoch seconds."""
    return time.time()


def new_id() -> str:
    return uuid.uuid4().hex


def iso(ts: float | int | None) -> str | None:
    """Epoch seconds -> ISO-8601 string (for API payloads)."""
    if ts is None:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(ts)))


def hours(h: float) -> float:
    return h * 3600.0


def round_or_none(x: float | None, digits: int = 2) -> float | None:
    if x is None:
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return round(float(x), digits)


# ---------------------------------------------------------------- enums


class SuiteStatus(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    RETIRED = "retired"


class RunKind(str, Enum):
    BASELINE = "baseline"
    UPDATE = "update"
    CANARY = "canary"
    PR_CHECK = "pr_check"
    MANUAL = "manual"


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"


class RunTrigger(str, Enum):
    MANUAL = "manual"
    MODEL_UPDATE = "model_update"
    SCHEDULE = "schedule"
    PR = "pr"


class Verdict(str, Enum):
    NONE = "none"
    MINOR = "minor"
    MAJOR = "major"


class BadgeState(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    UNKNOWN = "unknown"


class JobStatus(str, Enum):
    QUEUED = "queued"
    CLAIMED = "claimed"
    DONE = "done"
    FAILED = "failed"  # failed but retryable
    DEAD = "dead"  # exhausted retries (dead-letter)


class TriggerStatus(str, Enum):
    PENDING = "pending"
    FIRED = "fired"
    ACKNOWLEDGED = "acknowledged"
    BREACHED = "breached"


class Plan(str, Enum):
    FREE = "free"
    TEAM = "team"
    BUSINESS = "business"
    ENTERPRISE = "enterprise"


SCOPE_READ = "read"
SCOPE_WRITE = "write"
SCOPE_ADMIN = "admin"


# ---------------------------------------------------------------- dimensions

DIMENSIONS: tuple[str, ...] = (
    "correctness",
    "effectiveness",
    "security",
    "discoverability",
    "efficiency",
)


class DimensionScores(dict):
    """Per-dimension scores, each 0-100. Missing keys default to None."""

    KEYS: ClassVar[tuple[str, ...]] = DIMENSIONS

    @classmethod
    def make(cls, **values: float | None) -> DimensionScores:
        return cls({k: values.get(k) for k in DIMENSIONS})


# ---------------------------------------------------------------- eval cases


class EvalCase(dict):
    """AAIF-style eval case (evals/evals.json convention).

    Required keys: ``id``, ``name``, ``prompt``, ``expected``.
    ``expected`` supports ``must_contain`` (list[str]) and ``must_not_contain``
    (list[str]) with ``mode`` = "all" | "any".
    """

    ALLOWED_KEYS: ClassVar[set[str]] = {
        "id",
        "name",
        "prompt",
        "expected",
        "weight",
        "judged",
        "timeout_s",
        "tags",
    }

    def __getattr__(self, item: str) -> Any:
        try:
            return self[item]
        except KeyError as e:  # pragma: no cover - convenience accessor
            raise AttributeError(item) from e

    @classmethod
    def make(cls, case: dict) -> EvalCase:
        missing = {"id", "name", "prompt", "expected"} - set(case)
        if missing:
            raise ValueError(f"eval case missing required keys: {sorted(missing)}")
        expected = case["expected"]
        if not isinstance(expected, dict):
            raise ValueError("eval case 'expected' must be an object")
        if not expected.get("must_contain") and not expected.get("must_not_contain"):
            raise ValueError("eval case 'expected' needs must_contain or must_not_contain")
        return cls(case)


def check_expectation(expected: dict, output: str) -> bool:
    """Deterministic checker (case-insensitive): all/any of must_contain,
    none of must_not_contain."""
    mode = expected.get("mode", "all")
    must = expected.get("must_contain") or []
    must_not = expected.get("must_not_contain") or []
    out = (output or "").lower()
    if must_not and any(p.lower() in out for p in must_not):
        return False
    if not must:
        # no required content and no forbidden pattern hit -> pass
        return True
    hit = [p.lower() in out for p in must]
    return all(hit) if mode == "all" else any(hit)


# ---------------------------------------------------------------- completions


class Completion(dict):
    """A model completion result."""

    def __getattr__(self, item: str) -> Any:
        try:
            return self[item]
        except KeyError as e:
            raise AttributeError(item) from e

    @classmethod
    def make(cls, text: str, tokens: int | None = None, model: str = "") -> Completion:
        if tokens is None:
            tokens = max(1, len(text.split()))
        return cls({"text": text, "tokens": tokens, "model": model})


# ---------------------------------------------------------------- SLA


def sla_due(released_at: float, sla_hours: float) -> float:
    return released_at + hours(sla_hours)


ResultStatus = Literal["ok", "error"]
