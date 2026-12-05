"""evals/evals.json reader/writer (AAIF convention).

Layout inside a skill directory:

    skills/<skill>/SKILL.md
    skills/<skill>/evals/evals.json

evals.json shape::

    {
      "version": 1,
      "cases": [
        {"id": "...", "name": "...", "prompt": "...",
         "expected": {"must_contain": ["..."], "mode": "all"},
         "weight": 1.0, "judged": true}
      ]
    }
"""

from __future__ import annotations

import json

from ..domain.types import EvalCase


class EvalsFormatError(ValueError):
    pass


def parse_evals_content(content: str, source_path: str = "evals/evals.json") -> list[EvalCase]:
    """Parse and validate evals.json content -> list of EvalCase."""
    if not content or not content.strip():
        raise EvalsFormatError(f"{source_path}: empty evals file")
    try:
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise EvalsFormatError(f"{source_path}: invalid JSON: {e}") from e
    return validate_evals(data, source_path)


def validate_evals(data: object, source_path: str = "evals/evals.json") -> list[EvalCase]:
    if not isinstance(data, dict):
        raise EvalsFormatError(f"{source_path}: top level must be an object")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise EvalsFormatError(f"{source_path}: 'cases' must be a non-empty list")
    seen_ids: set[str] = set()
    parsed: list[EvalCase] = []
    for i, raw in enumerate(cases):
        if not isinstance(raw, dict):
            raise EvalsFormatError(f"{source_path}: case[{i}] must be an object")
        try:
            case = EvalCase.make(raw)
        except ValueError as e:
            raise EvalsFormatError(f"{source_path}: case[{i}]: {e}") from e
        if case["id"] in seen_ids:
            raise EvalsFormatError(f"{source_path}: duplicate case id {case['id']!r}")
        seen_ids.add(case["id"])
        parsed.append(case)
    return parsed


def write_evals_content(cases: list[EvalCase], version: int = 1) -> str:
    """Serialize cases to canonical evals.json content (sorted, indented)."""
    payload = {
        "version": version,
        "cases": [_canonical(dict(c)) for c in cases],
    }
    return json.dumps(payload, indent=2, sort_keys=False) + "\n"


def load_evals_dict(cases: list[EvalCase], version: int = 1) -> dict:
    return {"version": version, "cases": [_canonical(dict(c)) for c in cases]}


def _canonical(case: dict) -> dict:
    keys = [
        "id", "name", "prompt", "expected", "weight", "judged", "timeout_s", "tags",
    ]
    return {k: case[k] for k in keys if k in case}
