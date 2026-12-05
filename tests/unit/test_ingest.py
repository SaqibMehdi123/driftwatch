"""Unit tests - M1: GitHub client port and repo ingestion."""

import pytest
from conftest import sample_repo

from driftwatch.m1_adapters.github import FakeGitHubClient, GitHubClient
from driftwatch.m1_adapters.ingester import (
    RepoSnapshot,
    discover_skills,
    ingest_repo,
)


class TestFakeGitHub:
    async def test_list_and_get(self):
        client = FakeGitHubClient(repos={"acme/r@main": {"a/SKILL.md": "x"}})
        assert await client.list_repo_files("acme/r@main") == ["a/SKILL.md"]
        f = await client.get_file("acme/r@main", "a/SKILL.md")
        assert f.content == "x"

    async def test_ref_fallback_without_rev(self):
        client = FakeGitHubClient(repos={"acme/r@v2": {"a": "1"}})
        assert await client.list_repo_files("acme/r") == ["a"]

    async def test_missing_repo(self):
        client = FakeGitHubClient(repos={})
        with pytest.raises(KeyError):
            await client.list_repo_files("nope@main")

    async def test_missing_file(self):
        client = FakeGitHubClient(repos={"a/b@c": {"x": "1"}})
        with pytest.raises(KeyError):
            await client.get_file("a/b@c", "y")

    async def test_calls_recorded(self):
        client = FakeGitHubClient(repos={"a/b@c": {"x": "1"}})
        await client.list_repo_files("a/b@c")
        await client.get_file("a/b@c", "x")
        assert client.calls == ["list:a/b@c", "get:a/b@c:x"]


class TestSplitRef:
    def test_valid(self):
        assert GitHubClient.split_ref("acme/repo@sha123") == ("acme", "repo", "sha123")

    def test_default_head(self):
        assert GitHubClient.split_ref("acme/repo") == ("acme", "repo", "HEAD")

    def test_invalid(self):
        with pytest.raises(ValueError, match="owner/repo@ref"):
            GitHubClient.split_ref("justname")


class TestDiscoverSkills:
    def test_pairs_evals(self):
        paths = [
            "skills/a/SKILL.md",
            "skills/a/evals/evals.json",
            "skills/b/SKILL.md",
            "README.md",
        ]
        found = discover_skills(paths)
        assert [d.path for d in found] == ["skills/a/SKILL.md", "skills/b/SKILL.md"]
        assert found[0].evals_path == "skills/a/evals/evals.json"
        assert found[1].evals_path is None

    def test_ignores_non_skill_files(self):
        assert discover_skills(["x.py", "SKILL.md.bak"]) == []

    def test_root_level_skill(self):
        paths = ["SKILL.md", "evals/evals.json"]
        found = discover_skills(paths)
        assert found[0].path == "SKILL.md"
        assert found[0].evals_path == "evals/evals.json"


class TestBuildSkill:
    def test_files_and_optional_evals(self):
        files = RepoSnapshot.build_skill("s", "A skill that does things nicely")
        assert "skills/s/SKILL.md" in files
        assert "skills/s/evals/evals.json" not in files  # no bundled cases
        files2 = RepoSnapshot.build_skill(
            "s", "desc",
            extra_cases=[{"id": "c1", "name": "n", "prompt": "p",
                          "expected": {"must_contain": ["x"]}}],
        )
        assert "skills/s/evals/evals.json" in files2


class TestIngestRepo:
    async def test_happy_path(self, session, org):
        snap = sample_repo(skills=2)
        report = await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        assert len(report.upserted) == 2
        assert report.failed == []
        assert all(s.startswith("skill-") for s in report.upserted)

    async def test_idempotent_upsert(self, session, org):
        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        report = await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        assert len(report.upserted) == 1  # same skill refreshed, not duplicated
        from driftwatch.db import repo as r

        _skills, total = await r.list_skills(session, org.id)
        assert total == 1

    async def test_bad_manifest_collected_not_fatal(self, session, org):
        from driftwatch.m1_adapters.github import FakeGitHubClient

        bad = RepoSnapshot.build_skill("good", "A good skill that works")
        files = dict(bad)
        files["skills/broken/SKILL.md"] = "no frontmatter here"
        client = FakeGitHubClient(repos={"x@y": files})
        report = await ingest_repo(session, org.id, "x@y", client)
        assert report.upserted == ["good"]
        assert len(report.failed) == 1
        assert "broken" in report.failed[0]["path"]

    async def test_bundled_evals_stored(self, session, org):
        case = {"id": "c1", "name": "n", "prompt": "p",
                "expected": {"must_contain": ["target"]}}
        snap = sample_repo(skills=1)
        files = dict(snap.files)
        files.update(RepoSnapshot.build_skill(
            "bundled", "Bundled skill with author evals", extra_cases=[case]))
        from driftwatch.m1_adapters.github import FakeGitHubClient

        client = FakeGitHubClient(repos={snap.ref: files})
        await ingest_repo(session, org.id, snap.ref, client)
        await session.commit()
        from driftwatch.db import repo as r

        skills, _ = await r.list_skills(session, org.id)
        meta = next(s.meta_json for s in skills if s.name == "bundled")
        assert meta["bundled_evals"] == [case]
        assert meta["evals_path"] == "skills/bundled/evals/evals.json"
