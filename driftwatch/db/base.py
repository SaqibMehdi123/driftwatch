"""Async database engine and session management.

- SQLite (dev/test): WAL enabled for concurrent readers + single writer.
- Postgres (production): asyncpg pool sized via settings.

All timestamps are epoch floats (see domain.types).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ..config import get_settings


def create_engine(database_url: str | None = None, **kwargs) -> AsyncEngine:
    settings = get_settings()
    url = database_url or settings.database_url
    if url.startswith("sqlite"):
        kwargs.setdefault("connect_args", {"timeout": 30})
        return create_async_engine(url, **kwargs)
    # Postgres: pool sized for horizontal API replicas
    kwargs.setdefault("pool_size", settings.db_pool_size)
    kwargs.setdefault("max_overflow", settings.db_max_overflow)
    kwargs.setdefault("pool_pre_ping", True)
    return create_async_engine(url, **kwargs)


def enable_sqlite_wal(engine: AsyncEngine) -> None:
    """Enable WAL + busy timeout on SQLite for concurrency (idempotent)."""
    sync_engine: Engine = engine.sync_engine

    @event.listens_for(sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _record):  # pragma: no cover - driver callback
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


class Database:
    """Owns the engine + session factory; one instance per process."""

    def __init__(self, engine: AsyncEngine, session_factory: async_sessionmaker[AsyncSession]):
        self.engine = engine
        self.session_factory = session_factory
        self._lock = asyncio.Lock()

    @classmethod
    def create(cls, database_url: str | None = None) -> Database:
        engine = create_engine(database_url)
        if (database_url or "").startswith("sqlite") or engine.url.drivername.startswith(
            "sqlite"
        ):
            enable_sqlite_wal(engine)
        return cls(engine, make_session_factory(engine))

    def session(self) -> AsyncSession:
        return self.session_factory()

    async def session_scope(self) -> AsyncIterator[AsyncSession]:
        """Context-managed session with commit/rollback."""
        async with self.session() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def dispose(self) -> None:
        await self.engine.dispose()


# Ibis-style: DB module is the default per-process database for the API/worker.
_database: Database | None = None


def get_database() -> Database:
    global _database
    if _database is None:
        _database = Database.create()
    return _database


def set_database(db: Database) -> None:
    """Test/CLI override."""
    global _database
    _database = db
