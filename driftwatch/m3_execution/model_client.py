"""Model client implementations (M3) - BYOK completion access.

- ``MockModelClient``: deterministic scripted behavior. Powers tests, demos
  and CI with zero model spend. Behavior is per-model, which is exactly how
  drift is simulated: model v1 answers correctly, the drifted v2 does not.
- ``AnthropicClient`` / ``OpenAIClient``: real BYOK HTTP clients, keys passed
  per request (never stored in plaintext).

All clients implement ModelClientPort. Failures raise ModelError; the run
orchestrator converts that into a failed run, never a crash.
"""

from __future__ import annotations

import httpx

from ..config import get_settings
from ..domain.types import Completion


class ModelError(RuntimeError):
    pass


# ---- M3 harness contract: how skill instructions are injected into systems ----
SKILL_BLOCK = "### SKILL INSTRUCTIONS"


def extract_skill_name(skill_block: str) -> str:
    for line in skill_block.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("name:"):
            return stripped[5:].strip().strip("'\"")
    return ""


def extract_description_words(skill_block: str, limit: int = 24) -> list[str]:
    words: list[str] = []
    for line in skill_block.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("description:"):
            words = _words(stripped[12:])
            break
    return words[:limit]


def extract_steps(skill_block: str, limit: int = 3) -> list[str]:
    """First bullet/numbered lines of the skill body (docs/usage section)."""
    steps: list[str] = []
    for line in skill_block.splitlines():
        stripped = line.strip()
        if _is_step(stripped) and len(stripped) > 8:
            steps.append(stripped.lstrip("-*+0123456789. ").strip()[:80])
        if len(steps) >= limit:
            break
    return steps


def _is_step(line: str) -> bool:
    import re

    return bool(re.match(r"^[-*+\d]+[.)]?\s+\S", line))


def _words(text: str) -> list[str]:
    return [w for w in text.split() if w]


# ---------------------------------------------------------------- mock


class ScriptedBehavior:
    """Deterministic (system, prompt) -> completion text.

    The contract with the built-in evaluator and the M2 generator:
    - with skill instructions injected (SKILL_BLOCK in system): the response
      echoes the skill name, description vocabulary and documented steps -
      exactly what a skill-following agent produces
    - without the skill: a generic response with no skill content
    - degraded models (drift simulation): fail to apply the skill at all
    """

    def __init__(self, degraded: bool = False):
        self.degraded = degraded

    def __call__(self, system: str, prompt: str) -> str:
        block = system.split(SKILL_BLOCK, 1)
        skilled = len(block) == 2
        if self.degraded:
            return (
                "SKILLED RESPONSE COULD NOT BE PRODUCED. "
                "The model cannot apply the skill instructions. degraded output."
            )
        if skilled:
            skill = block[1]
            name = extract_skill_name(skill) or "skill"
            words = " ".join(extract_description_words(skill))
            steps = " ".join(extract_steps(skill))
            return f"SKILLED: {name} {words} {steps}".strip()
        return (
            "GENERIC: I will try my best without specific instructions. "
            "No skill content available."
        )


class MockModelClient:
    """Deterministic mock. ``scripts`` maps model_id -> behavior callable.

    Models listed in ``DW_MOCK_DEGRADED_MODELS`` (settings) behave degraded by
    default, which is how drift events are simulated through the real worker
    path in tests and demos.
    """

    def __init__(self, scripts: dict[str, object] | None = None, default=None):
        self.scripts = dict(scripts or {})
        self.default = default or ScriptedBehavior(degraded=False)
        self._degraded_behavior = ScriptedBehavior(degraded=True)
        self.calls: list[tuple[str, str, str]] = []

    def _degraded_models(self) -> set[str]:
        # evaluated per call so config changes (DW_MOCK_DEGRADED_MODELS)
        # apply to already-constructed clients
        from ..config import get_settings

        return {
            m.strip()
            for m in get_settings().mock_degraded_models.split(",")
            if m.strip()
        }

    async def complete(
        self, model: str, system: str, prompt: str, api_key: str = ""
    ) -> Completion:
        self.calls.append((model, system[:80], prompt[:80]))
        if model in self.scripts:
            behavior = self.scripts[model]
        elif model in self._degraded_models():
            behavior = self._degraded_behavior
        else:
            behavior = self.default
        text = behavior(system, prompt)
        return Completion.make(text=text, tokens=len(text.split()), model=model)


def _keywords_from(prompt: str) -> str:
    words = [w.strip(".,:;!?()[]'\"`").lower() for w in prompt.split()]
    keep = [w for w in words if len(w) > 3][:6]
    return " ".join(keep) if keep else "task"


# ---------------------------------------------------------------- real clients


class _HttpModelClient:
    provider = "abstract"

    async def complete(self, model: str, system: str, prompt: str, api_key: str = "") -> Completion:
        raise NotImplementedError


class AnthropicClient:
    """BYOK Anthropic Messages API client."""

    provider = "anthropic"
    BASE = "https://api.anthropic.com/v1/messages"

    def __init__(self, timeout: float = 60.0):
        self._timeout = timeout

    async def complete(
        self, model: str, system: str, prompt: str, api_key: str = ""
    ) -> Completion:
        if not api_key:
            raise ModelError("missing BYOK api key for anthropic")
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                self.BASE,
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 1024,
                    "system": system,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
        if resp.status_code >= 400:
            raise ModelError(f"anthropic {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        text = "".join(b.get("text", "") for b in data.get("content", []))
        usage = data.get("usage", {})
        return Completion.make(
            text=text,
            tokens=int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0)),
            model=model,
        )


class OpenAIClient:
    """BYOK OpenAI chat completions client."""

    provider = "openai"
    BASE = "https://api.openai.com/v1/chat/completions"

    def __init__(self, timeout: float = 60.0):
        self._timeout = timeout

    async def complete(
        self, model: str, system: str, prompt: str, api_key: str = ""
    ) -> Completion:
        if not api_key:
            raise ModelError("missing BYOK api key for openai")
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                self.BASE,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": model,
                    "max_tokens": 1024,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
        if resp.status_code >= 400:
            raise ModelError(f"openai {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        usage = data.get("usage", {})
        return Completion.make(
            text=text,
            tokens=int(usage.get("total_tokens", 0)) or None,
            model=model,
        )


def make_model_client():
    backend = get_settings().model_backend
    if backend == "anthropic":
        return AnthropicClient()
    if backend == "openai":
        return OpenAIClient()
    if backend == "mock":
        return MockModelClient()
    raise ModelError(f"unknown model backend: {backend}")
