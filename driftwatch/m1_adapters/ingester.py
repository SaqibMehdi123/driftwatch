"""Repo ingestion (M1): discover SKILL.md assets, parse manifests, upsert skills.

Skill directory convention (AAIF)::

    <anywhere>/skills/<skill-name>/SKILL.md
    <anywhere>/skills/<skill-name>/evals/evals.json   (optional)

``discover_skills`` scans the repo file list for SKILL.md files; ``ingest_repo``
fetches + parses them and upserts rows via the repository layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from ..db import repo as r
from ..domain.types import now
from .evals_io import EvalsFormatError, parse_evals_content
from .github import FakeGitHubClient, GitHubClient
from .manifest import ManifestError, parse_manifest

SKILL_FILENAME = "SKILL.md"
EVALS_FILENAME = "evals/evals.json"


@dataclass
class DiscoveredSkill:
    path: str
    evals_path: str | None = None


@dataclass
class IngestReport:
    source_ref: str
    discovered: list[DiscoveredSkill] = field(default_factory=list)
    upserted: list[str] = field(default_factory=list)  # skill names
    failed: list[dict] = field(default_factory=list)  # {"path": ..., "error": ...}


def discover_skills(paths: list[str]) -> list[DiscoveredSkill]:
    """All SKILL.md files in a repo tree, paired with sibling evals.json."""
    path_set = set(paths)
    found: list[DiscoveredSkill] = []
    for p in paths:
        if p.rsplit("/", 1)[-1] != SKILL_FILENAME:
            continue
        evals_path = None
        if "/" in p:
            dir_ = p.rsplit("/", 1)[0]
            candidate = f"{dir_}/{EVALS_FILENAME}"
            if candidate in path_set:
                evals_path = candidate
        else:
            if EVALS_FILENAME in path_set:
                evals_path = EVALS_FILENAME
        found.append(DiscoveredSkill(path=p, evals_path=evals_path))
    return sorted(found, key=lambda d: d.path)


async def ingest_repo(
    session: AsyncSession,
    org_id: str,
    source_ref: str,
    client: GitHubClient | FakeGitHubClient,
    max_skills: int = 1000,
) -> IngestReport:
    """Fetch tree, discover skills, parse manifests (+ evals if present),
    upsert skill rows. Failures are collected per-path, never fatal."""
    report = IngestReport(source_ref=source_ref)
    paths = await client.list_repo_files(source_ref)
    report.discovered = discover_skills(paths)[:max_skills]
    for d in report.discovered:
        try:
            file = await client.get_file(source_ref, d.path)
            manifest = parse_manifest(file.content, source_path=d.path)
            evals: list[dict] = []
            if d.evals_path:
                raw = await client.get_file(source_ref, d.evals_path)
                cases = parse_evals_content(raw.content, d.evals_path)
                evals = [dict(c) for c in cases]
            meta = manifest.to_meta()
            meta["evals_path"] = d.evals_path
            meta["bundled_evals"] = evals
            meta["bundled_cases"] = len(evals)
            await r.upsert_skill(
                session,
                org_id=org_id,
                source_ref=source_ref,
                path=d.path,
                name=manifest.name,
                manifest_yaml=file.content,
                meta=meta,
            )
            report.upserted.append(manifest.name)
        except (ManifestError, EvalsFormatError, KeyError) as e:
            report.failed.append({"path": d.path, "error": str(e)[:500]})
    return report


@dataclass
class RepoSnapshot:
    """A lightweight in-memory repo: used by the demo flow and tests."""

    ref: str
    files: dict[str, str] = field(default_factory=dict)

    def as_fake_client(self) -> FakeGitHubClient:
        return FakeGitHubClient(repos={self.ref: self.files})

    @staticmethod
    def build_skill(
        name: str,
        description: str,
        body: str = "## Usage\nFollow the steps carefully.",
        version: str = "1.0.0",
        dir_: str = "skills",
        extra_cases: list[dict] | None = None,
    ) -> dict[str, str]:
        """Create the standard two files for a skill; returns {path: content}."""
        skill_md = (
            "---\n"
            f"name: {name}\n"
            f"description: {description}\n"
            f"version: {version}\n"
            "license: Apache-2.0\n"
            "---\n\n"
            f"{body}\n"
        )
        files = {f"{dir_}/{name}/SKILL.md": skill_md}
        if extra_cases:
            import json

            evals = {"version": 1, "cases": extra_cases}
            files[f"{dir_}/{name}/evals/evals.json"] = json.dumps(evals, indent=2)
        return files


def snapshot_for_repo(ref: str, skills: list[dict[str, str]]) -> RepoSnapshot:
    files: dict[str, str] = {}
    for f in skills:
        files.update(f)
    return RepoSnapshot(ref=ref, files=files)


def freshness_meta() -> dict:
    return {"ingested_at": now()}
