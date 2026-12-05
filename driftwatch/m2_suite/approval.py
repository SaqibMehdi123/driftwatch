"""Approval workflow (M2): draft -> approved, with baseline-run handoff.

Approval is the quality gate for noise control: an approved suite becomes the
fixed reference the drift engine diffs against. Retiring prior suites keeps
exactly one approved suite per skill (the active contract).
"""

from __future__ import annotations

import json
import re

import yaml
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import repo as r
from ..db.models import Skill, Suite
from ..domain.types import EvalCase, now
from ..m1_adapters.manifest import ManifestError, parse_manifest
from .generator import draft_suite


def suite_from_skill(skill) -> dict:
    """Parse the stored SKILL.md and draft a fresh suite for it."""
    try:
        manifest = parse_manifest(skill.manifest_yaml, source_path=skill.path)
    except ManifestError as e:
        raise ValueError(f"stored manifest invalid: {e}") from e
    bundled: list[dict] = []
    if (skill.meta_json or {}).get("bundled_evals"):
        bundled = skill.meta_json["bundled_evals"]
    return draft_suite(manifest, bundled)


def store_bundled_evals(meta: dict, evals_json_content: str) -> dict:
    """Attach validated bundled cases to skill meta (called by the ingest path
    when the caller has the raw evals.json)."""
    cases = json.loads(evals_json_content or "{}").get("cases", [])
    meta = dict(meta or {})
    meta["bundled_evals"] = [
        c for c in cases if isinstance(c, dict) and _valid_case_shape(c)
    ]
    return meta


async def create_draft(
    s: AsyncSession, org_id: str, skill_id: str
) -> Suite:
    """Draft a new suite version for a skill (status=draft)."""
    skill: Skill | None = await r.get_skill(s, skill_id, org_id)
    if not skill:
        raise KeyError(f"skill not found: {skill_id}")
    suite_doc = suite_from_skill(skill)
    cases = [EvalCase.make(c) for c in suite_doc["cases"]]
    suite = await r.create_suite(s, org_id, skill_id, [dict(c) for c in cases])
    return suite


async def approve_suite(
    s: AsyncSession, org_id: str, suite_id: str, approved_by: str
) -> dict:
    """Approve a draft suite: set status, retire other approved suites,
    enqueue the baseline run. Returns {"suite", "run"} ids."""
    suite = await r.get_suite(s, suite_id, org_id)
    if not suite:
        raise KeyError(f"suite not found: {suite_id}")
    if suite.status != "draft":
        raise ValueError(f"suite {suite_id} is {suite.status}, not draft")
    skill = await r.get_skill(s, suite.skill_id, suite.org_id)
    if not skill or not skill.active:
        raise ValueError("skill missing or inactive")

    updated = await r.set_suite_status(s, suite_id, "approved", approved_by=approved_by)
    await r.retire_other_suites(s, suite.skill_id, suite_id)
    run = await r.create_run(
        s, org_id, suite.skill_id, suite_id, kind="baseline", trigger="manual"
    )
    await r.enqueue_job(
        s,
        "run_suite",
        {"run_id": run.id},
        dedupe_key=f"run:{run.id}",
    )
    await r.add_audit(
        s, "suite.approved", actor=approved_by, org_id=org_id, target=suite_id
    )
    return {"suite": updated, "run": run, "approved_at": now()}


def _valid_case_shape(case: dict) -> bool:
    try:
        EvalCase.make(case)
        return True
    except ValueError:
        return False


def manifest_summary(manifest_yaml: str) -> dict:
    """Small manifest digest for API responses."""
    try:
        data = yaml.safe_load((manifest_yaml.split("---") or ["", ""])[1]) or {}
    except yaml.YAMLError:
        return {}
    return {
        "name": data.get("name"),
        "description": (data.get("description") or "")[:200],
        "version": data.get("version"),
    }


SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
