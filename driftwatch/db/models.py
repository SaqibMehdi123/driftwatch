"""ORM schema. Postgres-ready tables, validated on SQLite in dev/test.

Conventions:
- id: uuid hex string PK (portable, no sequence contention across shards)
- timestamps: epoch float seconds (cross-dialect sortable/comparable)
- enums: stored as strings
- FKs indexed; hot query paths covered with composite indexes
"""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Org(Base):
    __tablename__ = "orgs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    plan: Mapped[str] = mapped_column(String(20), default="free")
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


class User(Base):
    """Console accounts: email + password login (M7).

    The console session is a normal org-scoped API token minted at login;
    this table only proves who typed the password. Passwords are stored as
    ``pbkdf2_sha256$<iterations>$<salt>$<hash>`` (never reversible).
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)
    last_login_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class ApiToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    # logical FK -> users.id (plain column: added by migration 003 on
    # existing installs; set for tokens minted at console login)
    user_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    name: Mapped[str] = mapped_column(String(200), default="default")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    scopes: Mapped[str] = mapped_column(String(100), default="read,write")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    last_used_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


class Skill(Base):
    __tablename__ = "skills"
    __table_args__ = (UniqueConstraint("org_id", "source_ref", "path", name="uq_skill_path"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    source_type: Mapped[str] = mapped_column(String(30), default="github")
    source_ref: Mapped[str] = mapped_column(String(500))  # e.g. owner/repo@ref
    path: Mapped[str] = mapped_column(String(1000))  # path to SKILL.md
    name: Mapped[str] = mapped_column(String(300))
    manifest_yaml: Mapped[str] = mapped_column(Text, default="")
    meta_json: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[float] = mapped_column(Float, default=0.0)


Index("ix_skills_org_active", Skill.org_id, Skill.active)


class Suite(Base):
    __tablename__ = "suites"
    __table_args__ = (UniqueConstraint("skill_id", "version", name="uq_suite_version"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    skill_id: Mapped[str] = mapped_column(ForeignKey("skills.id"), index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    cases: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    created_at: Mapped[float] = mapped_column(Float, default=0.0)
    approved_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class Baseline(Base):
    __tablename__ = "baselines"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("suites.id"), index=True)
    skill_id: Mapped[str] = mapped_column(ForeignKey("skills.id"), index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    model_id: Mapped[str] = mapped_column(String(200), default="")
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    skill_id: Mapped[str] = mapped_column(ForeignKey("skills.id"), index=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("suites.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    trigger: Mapped[str] = mapped_column(String(30), default="manual")
    model_id: Mapped[str] = mapped_column(String(200), default="")
    model_release_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    finished_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


Index("ix_runs_org_created", Run.org_id, Run.created_at)
Index("ix_runs_skill_kind", Run.skill_id, Run.kind)


class RunCaseResult(Base):
    __tablename__ = "run_case_results"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    case_id: Mapped[str] = mapped_column(String(200))
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    passed_without_skill: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    scores: Mapped[dict] = mapped_column(JSON, default=dict)
    output_excerpt: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class ModelRelease(Base):
    __tablename__ = "model_releases"
    __table_args__ = (
        UniqueConstraint("provider", "model_id", "version", name="uq_release"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    provider: Mapped[str] = mapped_column(String(50), index=True)
    model_id: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(100))
    notes: Mapped[dict] = mapped_column(JSON, default=dict)
    released_at: Mapped[float] = mapped_column(Float, default=0.0)


class ModelKey(Base):
    """BYOK model keys, encrypted at rest via the vault (M3)."""

    __tablename__ = "model_keys"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    label: Mapped[str] = mapped_column(String(100), default="default")
    provider: Mapped[str] = mapped_column(String(50), default="anthropic")
    ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


class Trigger(Base):
    __tablename__ = "triggers"
    __table_args__ = (UniqueConstraint("org_id", "model_release_id", name="uq_trigger"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    model_release_id: Mapped[str] = mapped_column(ForeignKey("model_releases.id"))
    sla_due_at: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[float] = mapped_column(Float, default=0.0)
    fired_at: Mapped[float | None] = mapped_column(Float, nullable=True)


class DriftEval(Base):
    __tablename__ = "drift_evals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    skill_id: Mapped[str] = mapped_column(ForeignKey("skills.id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    baseline_id: Mapped[str] = mapped_column(ForeignKey("baselines.id"))
    verdict: Mapped[str] = mapped_column(String(10))
    dimensions: Mapped[dict] = mapped_column(JSON, default=dict)
    strikes: Mapped[int] = mapped_column(Integer, default=0)
    significant: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


Index("ix_drift_org_skill_created", DriftEval.org_id, DriftEval.skill_id, DriftEval.created_at)


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    skill_id: Mapped[str] = mapped_column(ForeignKey("skills.id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"))
    kind: Mapped[str] = mapped_column(String(20), default="drift")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    badge_state: Mapped[str] = mapped_column(String(10), default="unknown")
    signature: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


class Webhook(Base):
    __tablename__ = "webhooks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("orgs.id"), index=True)
    url: Mapped[str] = mapped_column(String(1000))
    secret: Mapped[str] = mapped_column(String(64))
    events: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


class Event(Base):
    """Outbox: written transactionally with state changes, delivered async.

    org_id is nullable for system-level events (e.g. job dead letters)."""

    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    delivered_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    delivery_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


Index("ix_events_org_undelivered", Event.org_id, Event.delivered_at)


class Job(Base):
    """Durable job queue row (claim via SKIP LOCKED on Postgres / single
    transaction on SQLite). Backoff and dead-lettering handled by the queue."""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    type: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    run_at: Mapped[float] = mapped_column(Float, default=0.0, index=True)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    locked_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[float] = mapped_column(Float, default=0.0)


class RateLimitHit(Base):
    """Fixed-window rate limit counters, correct across API replicas."""

    __tablename__ = "rate_limit_hits"
    __table_args__ = (
        UniqueConstraint("token_id", "window_start", name="uq_rate_window"),
    )

    token_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start: Mapped[float] = mapped_column(Float, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[float] = mapped_column(Float, default=0.0, index=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    org_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(200), default="system")
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[float] = mapped_column(Float, default=0.0)


ALL_TABLES = (
    Org,
    User,
    ApiToken,
    Skill,
    Suite,
    Baseline,
    Run,
    RunCaseResult,
    ModelRelease,
    ModelKey,
    Trigger,
    DriftEval,
    Report,
    Webhook,
    Event,
    Job,
    RateLimitHit,
    AuditLog,
)
