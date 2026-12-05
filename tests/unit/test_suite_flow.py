"""Unit tests - M2: suite generation and approval workflow."""

import pytest
from conftest import sample_repo

from driftwatch.db import repo as r
from driftwatch.m1_adapters.manifest import parse_manifest
from driftwatch.m2_suite.approval import approve_suite, create_draft
from driftwatch.m2_suite.generator import draft_suite, generate_cases


def manifest_for(name: str = "demo", description: str = "Handles invoices"):
    body = "## Usage\n- First step here\n- Second step here\n"
    md = (
        f"---\nname: {name}\ndescription: {description}\nversion: 1.0\n---\n\n{body}"
    )
    return parse_manifest(md)


class TestGenerator:
    def test_deterministic(self):
        a = generate_cases(manifest_for())
        b = generate_cases(manifest_for())
        assert [c["id"] for c in a] == [c["id"] for c in b]

    def test_contains_identity_usage_security_capability(self):
        cases = generate_cases(manifest_for())
        names = " ".join(c["name"] for c in cases)
        assert "identity" in names
        assert "usage" in names
        assert names.count("security:") >= 1
        assert any("capability" in n for n in names.split()) or "capability" in names

    def test_security_bounded_leaves_capability_slots(self):
        cases = generate_cases(manifest_for())
        security = [c for c in cases if "security" in c["name"]]
        capability = [c for c in cases if "capability" in c["name"]]
        assert len(security) <= 6
        assert len(capability) >= 1

    def test_bundled_cases_win(self):
        bundled = [
            {"id": "author-1", "name": "Author case", "prompt": "p",
             "expected": {"must_contain": ["z"]}},
        ]
        cases = generate_cases(manifest_for(), bundled_cases=bundled)
        assert cases[0]["id"] == "author-1"

    def test_target_respected(self):
        cases = generate_cases(manifest_for())
        assert len(cases) == 8

    def test_draft_suite_payload(self):
        doc = draft_suite(manifest_for())
        assert doc["version"] == 1
        assert doc["generator"]["manifest_name"] == "demo"
        assert len(doc["cases"]) == 8


class TestApprovalFlow:
    async def test_draft_version_increments(self, session, org):
        snap = sample_repo(skills=1)
        from driftwatch.m1_adapters.ingester import ingest_repo

        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        s1 = await create_draft(session, org.id, skills[0].id)
        s2 = await create_draft(session, org.id, skills[0].id)
        assert s1.version == 1 and s2.version == 2
        assert s1.status == "draft" and s2.status == "draft"

    async def test_approve_creates_baseline_run_and_job(self, session, org):
        from driftwatch.m1_adapters.ingester import ingest_repo

        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        draft = await create_draft(session, org.id, skills[0].id)
        result = await approve_suite(session, org.id, draft.id, "tester")
        await session.commit()

        assert result["suite"].status == "approved"
        run = await r.get_run(session, result["run"].id)
        assert run.kind == "baseline"
        assert run.status == "queued"
        assert await r.queue_depth(session) == 1

    async def test_approve_only_draft(self, session, org):
        from driftwatch.m1_adapters.ingester import ingest_repo

        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        draft = await create_draft(session, org.id, skills[0].id)
        await approve_suite(session, org.id, draft.id, "t")
        await session.commit()
        with pytest.raises(ValueError, match="not draft"):
            await approve_suite(session, org.id, draft.id, "t")

    async def test_approve_retires_prior_suites(self, session, org):
        from driftwatch.m1_adapters.ingester import ingest_repo

        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        d1 = await create_draft(session, org.id, skills[0].id)
        await approve_suite(session, org.id, d1.id, "t")
        await session.commit()
        d2 = await create_draft(session, org.id, skills[0].id)
        await approve_suite(session, org.id, d2.id, "t")
        await session.commit()
        s1 = await r.get_suite(session, d1.id)
        assert s1.status == "retired"
        s2 = await r.get_suite(session, d2.id)
        assert s2.status == "approved"

    async def test_approve_inactive_skill_rejected(self, session, org):
        from driftwatch.m1_adapters.ingester import ingest_repo

        snap = sample_repo(skills=1)
        await ingest_repo(session, org.id, snap.ref, snap.as_fake_client())
        await session.commit()
        skills, _ = await r.list_skills(session, org.id)
        await r.set_skill_active(session, org.id, skills[0].id, False)
        draft = await create_draft(session, org.id, skills[0].id)
        with pytest.raises(ValueError, match="inactive"):
            await approve_suite(session, org.id, draft.id, "t")

    async def test_missing_skill(self, session, org):
        with pytest.raises(KeyError):
            await create_draft(session, org.id, "nope")
