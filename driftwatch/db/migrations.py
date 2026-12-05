"""Versioned migrations with a ``schema_migrations`` ledger.

- Migration 001 creates the full schema from the ORM metadata (schema-as-code).
- Later migrations are explicit Python functions; the runner applies them in
  order and records each applied version.

This is deliberately dependency-free (no Alembic) so the same runner works on
SQLite and Postgres, in tests and production. Swap path to Alembic is
documented in docs/runbook.md.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from .models import Base


async def _m001_initial_schema(engine: AsyncEngine) -> None:
    """Create all tables from ORM metadata (idempotent via checkfirst)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, checkfirst=True)


async def _m002_users(engine: AsyncEngine) -> None:
    """Console user accounts (email + password login, M7)."""
    from . import models as m

    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync_conn: m.User.__table__.create(sync_conn, checkfirst=True)
        )


async def _m003_token_user_link(engine: AsyncEngine) -> None:
    """api_tokens.user_id: which console user a token was minted for."""
    from sqlalchemy import inspect

    def _add(conn) -> None:
        cols = {c["name"] for c in inspect(conn).get_columns("api_tokens")}
        if "user_id" not in cols:
            conn.execute(text("ALTER TABLE api_tokens ADD COLUMN user_id VARCHAR(32)"))

    async with engine.begin() as conn:
        await conn.run_sync(_add)


Migration = Callable[[AsyncEngine], Awaitable[None]]

MIGRATIONS: list[tuple[str, Migration]] = [
    ("001_initial_schema", _m001_initial_schema),
    ("002_users", _m002_users),
    ("003_token_user_link", _m003_token_user_link),
]


async def migrate(engine: AsyncEngine) -> list[str]:
    """Apply pending migrations; returns the list of applied versions."""
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version VARCHAR(100) PRIMARY KEY, applied_at FLOAT NOT NULL)"
            )
        )
    async with engine.connect() as conn:
        rows = (
            (await conn.execute(text("SELECT version FROM schema_migrations"))).fetchall()
        )
        applied = {r[0] for r in rows}

    newly_applied: list[str] = []
    for version, fn in MIGRATIONS:
        if version in applied:
            continue
        await fn(engine)
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, applied_at) "
                    "VALUES (:v, :t)"
                ),
                {"v": version, "t": __import__("time").time()},
            )
        newly_applied.append(version)
    return newly_applied


async def reset_database(engine: AsyncEngine) -> None:
    """Drop everything and recreate (dev/demo only, never production)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.execute(text("DROP TABLE IF EXISTS schema_migrations"))
    await migrate(engine)
