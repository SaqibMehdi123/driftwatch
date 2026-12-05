"""Test fixtures: fresh throwaway DB per test, mock model, ASGI client."""

from __future__ import annotations

import os

import httpx
import pytest
import pytest_asyncio

os.environ.setdefault("DW_ENV", "local")
os.environ.setdefault("DW_MODEL_BACKEND", "mock")

from driftwatch.config import Settings, reset_settings
from driftwatch.db import Database, migrate
from driftwatch.db import repo as r
from driftwatch.m3_execution.model_client import MockModelClient
from driftwatch.m3_execution.vault import InMemoryVault


@pytest.fixture()
def settings(tmp_path):
    """Fresh isolated settings per test."""
    reset_settings()
    s = Settings(
        env="local",
        database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
        model_backend="mock",
        secret_key="test-secret-key-1",
        admin_api_key="test-admin-key",
        password_iterations=1000,  # fast hashes under test (not strength)
    )
    import driftwatch.config as cfg

    cfg._settings = s
    yield s
    reset_settings()
    os.environ.pop("DW_MOCK_DEGRADED_MODELS", None)


@pytest_asyncio.fixture()
async def db(settings):
    database = Database.create(settings.database_url)
    await migrate(database.engine)
    yield database
    await database.dispose()


@pytest_asyncio.fixture()
async def session(db):
    async with db.session() as s:
        yield s
        await s.rollback()


@pytest_asyncio.fixture()
async def org(db, session):
    org = await r.create_org(session, "Acme", "acme", plan="team")
    await session.commit()
    return org


@pytest.fixture()
def model_client():
    return MockModelClient()


@pytest.fixture()
def vault():
    return InMemoryVault()


def sample_repo(ref: str = "acme/skills@main", skills: int = 2) -> object:
    from driftwatch.m1_adapters.ingester import RepoSnapshot

    files = {}
    for i in range(skills):
        files.update(
            RepoSnapshot.build_skill(
                name=f"skill-{i}",
                description=f"Skill number {i} handles task type {i} "
                f"with checklist {i} and reporting.",
                body=(
                    f"## Usage\n{i}. First step for skill {i}\n"
                    f"{i}. Second step for skill {i}\n{i}. Third step\n"
                ),
            )
        )
    return RepoSnapshot(ref=ref, files=files)


@pytest.fixture()
def fake_github(monkeypatch):
    """Patch the API's GitHubClient to the in-memory fake (shared)."""
    from driftwatch.m1_adapters.github import FakeGitHubClient
    from driftwatch.m7_control import api as api_module

    snap = sample_repo(ref="acme/skills@main", skills=2)
    client = FakeGitHubClient(repos={snap.ref: snap.files})
    monkeypatch.setattr(api_module, "GitHubClient", lambda **kw: client)
    return snap


@pytest_asyncio.fixture()
async def app_client(db, settings):
    """Async HTTP client against the ASGI app (lifespan included)."""
    from driftwatch.m7_control.api import create_app

    app = create_app(db=db, run_migrations=False)
    transport = httpx.ASGITransport(app=app)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            client.app = app
            yield client
