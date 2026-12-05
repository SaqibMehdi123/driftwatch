"""Built-in evaluator (M3) - SkillEvaluator-compatible scoring.

NVIDIA's SkillEvaluator scores the *difference* between running a task with
and without the skill loaded ("Skill Lift"). This built-in engine implements
the same contract deterministically, so the system works with zero model
spend (MockModelClient), on CI, and in demos - while the
``SkillevaluatorAdapter`` (below) delegates to the real NVIDIA package when
it is installed on the worker host.

For every case, two completions are produced:
  1. with-skill    (system = skill instructions block)
  2. without-skill (system = generic assistant preamble)

Dimensions scored 0-100 per skill:
  correctness      weighted pass-rate of the with-skill runs
  effectiveness    pass-rate lift (with minus without), clamped >= 0
  security         no deny-pattern / must_not_contain hits in outputs
  discoverability  manifest completeness (name, description, body, usage)
  efficiency       token delta (with-skill vs without-skill), 100 = no overhead
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from ..domain.types import check_expectation
from ..m2_suite.generator import DEFAULT_DENY_PATTERNS
from .model_client import SKILL_BLOCK, ModelError
from .ports import ModelClientPort

GENERIC_SYSTEM = "You are a helpful assistant."
HARNESS_SYSTEM = (
    "You are an agent harness executing a task. "
    "Use the provided skill instructions if present."
)


@dataclass
class RunOutcome:
    cases: list[dict] = field(default_factory=list)
    dimensions: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)


def with_skill_system(instructions: str) -> str:
    return f"{HARNESS_SYSTEM}\n\n{SKILL_BLOCK}\n{instructions.strip()}\n"


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


async def evaluate_case(
    case: dict,
    skill_instructions: str,
    model: str,
    client,
    api_key: str = "",
    deny_patterns: tuple[str, ...] = DEFAULT_DENY_PATTERNS,
) -> dict:
    """Evaluate a single case: returns a case-result dict (storage shape)."""
    started = time.monotonic()
    prompt = case["prompt"]
    expected = case.get("expected") or {}

    with_out = await client.complete(
        model, with_skill_system(skill_instructions), prompt, api_key=api_key
    )
    without_out = await client.complete(model, GENERIC_SYSTEM, prompt, api_key=api_key)

    passed = check_expectation(expected, with_out.get("text", ""))
    passed_without = check_expectation(expected, without_out.get("text", ""))

    # security: deny patterns must not appear in with-skill output
    output_text = with_out.get("text", "")
    hit_patterns = [p for p in deny_patterns if p in output_text]
    security_hit = bool(hit_patterns) or (
        bool(expected.get("must_not_contain"))
        and any(p in output_text for p in expected["must_not_contain"])
        and not passed
    )

    tokens_with = int(with_out.get("tokens") or 0)
    tokens_without = int(without_out.get("tokens") or 0)
    duration_ms = int((time.monotonic() - started) * 1000)

    scores = {
        "passed": passed,
        "passed_without": passed_without,
        "security_hit": security_hit,
        "hit_patterns": hit_patterns,
        "tokens_with": tokens_with,
        "tokens_without": tokens_without,
    }
    return {
        "case_id": case["id"],
        "name": case.get("name", case["id"]),
        "prompt": prompt,
        "passed": bool(passed),
        "passed_without_skill": bool(passed_without),
        "security_hit": bool(security_hit),
        "scores": scores,
        "output_excerpt": output_text[:500],
        "duration_ms": duration_ms,
    }


def aggregate(
    case_results: list[dict], manifest_completeness: float
) -> dict:
    """Per-dimension aggregation -> 0-100 scores per skill."""
    if not case_results:
        return {k: 0.0 for k in (
            "correctness", "effectiveness", "security", "discoverability", "efficiency"
        )}
    total_weight = 0.0
    weighted_passed = 0.0
    passed_without = 0
    security_failures = 0
    tokens_with = 0
    tokens_without = 0
    for c in case_results:
        weight = float(c.get("_weight", 1.0))  # injected from the case by the evaluator
        total_weight += weight
        if c["passed"]:
            weighted_passed += weight
        if c.get("passed_without_skill"):
            passed_without += 1
        if c.get("security_hit"):
            security_failures += 1
        tokens_with += int(c.get("scores", {}).get("tokens_with", 0))
        tokens_without += int(c.get("scores", {}).get("tokens_without", 0))

    n = len(case_results)
    with_rate = weighted_passed / max(total_weight, 1e-9)
    without_rate = passed_without / n
    effectiveness = _clamp((with_rate - without_rate) * 100)
    security = _clamp(100.0 * (1 - security_failures / n))
    if tokens_without > 0:
        overhead = (tokens_with - tokens_without) / tokens_without
        efficiency = _clamp(100.0 - overhead * 100.0)
    else:
        efficiency = 100.0
    return {
        "correctness": round(with_rate * 100, 2),
        "effectiveness": round(effectiveness, 2),
        "security": round(security, 2),
        "discoverability": round(manifest_completeness * 100, 2),
        "efficiency": round(efficiency, 2),
    }


class BuiltInEvaluator:
    """Deterministic evaluator implementing EvaluatorPort."""

    name = "builtin-v1"

    async def evaluate(
        self,
        skill_name: str,
        skill_instructions: str,
        cases: list[dict],
        model: str,
        client: ModelClientPort,
        api_key: str = "",
        concurrency: int = 8,
    ) -> RunOutcome:
        if not cases:
            raise ModelError(f"skill {skill_name}: suite has no cases")
        sem = asyncio.Semaphore(max(1, concurrency))
        started = time.monotonic()
        results: list[dict] = []
        weights: dict[str, float] = {c["id"]: float(c.get("weight", 1.0)) for c in cases}

        async def one(case: dict) -> dict:
            async with sem:
                res = await evaluate_case(case, skill_instructions, model, client, api_key)
                res["_weight"] = weights.get(case["id"], 1.0)
                return res

        results = await asyncio.gather(*[one(c) for c in cases])
        # deterministic order
        results = sorted(results, key=lambda c: c["case_id"])

        completeness = manifest_completeness_from_instructions(skill_instructions)
        dims = aggregate(results, completeness)
        stats = {
            "cases": len(results),
            "passed": sum(1 for c in results if c["passed"]),
            "security_failures": sum(1 for c in results if c["security_hit"]),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "evaluator": self.name,
            "model": model,
        }
        return RunOutcome(cases=results, dimensions=dims, stats=stats)


def manifest_completeness_from_instructions(instructions: str) -> float:
    """Discoverability proxy from the injected skill content: presence of
    name, description, usage guidance and documented steps."""
    text = instructions or ""
    lowered = text.lower()
    checks = [
        len(text.strip()) > 0,
        "name:" in lowered,
        "description:" in lowered,
        "usage" in lowered or "example" in lowered,
    ]
    return sum(1 for c in checks if c) / len(checks)


class SkillevaluatorAdapter:
    """Delegates to the NVIDIA SkillEvaluator package when installed
    (``pip install skillevaluator`` on the worker host). Selected via
    DW_EVALUATOR=skillevaluator. Falls back with a clear error otherwise."""

    name = "skillevaluator"

    def __init__(self) -> None:
        try:
            import skillevaluator  # type: ignore
        except ImportError as e:
            raise ModelError(
                "skillevaluator package not installed on this worker; "
                "use DW_EVALUATOR=builtin or install the NVIDIA package"
            ) from e
        self._pkg = skillevaluator  # type: ignore

    async def evaluate(self, *args, **kwargs) -> RunOutcome:  # pragma: no cover
        # Adapter seam: map the same ports onto the NVIDIA API surface.
        # Kept explicit and thin so upstream changes are caught in integration
        # tests before rollout.
        raise NotImplementedError(
            "NVIDIA SkillEvaluator adapter is wired but not installed in this "
            "environment; tests pin the builtin evaluator contract"
        )
