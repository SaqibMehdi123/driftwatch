"""Ports for M3. Implementations must be stateless or externally owned."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from ..domain.types import Completion

if TYPE_CHECKING:  # avoid a runtime import cycle with the evaluator
    from .evaluator import RunOutcome


@runtime_checkable
class SandboxPort(Protocol):
    """Isolated execution of a harness command."""

    async def run(self, command: list[str], input_text: str = "", timeout_s: float = 30) -> dict:
        """Returns {"ok", "stdout", "stderr", "exit_code", "duration_ms"}."""
        ...


@runtime_checkable
class ModelClientPort(Protocol):
    """BYOK completion access. ``model`` identifies the exact model tested."""

    async def complete(self, model: str, system: str, prompt: str, api_key: str = "") -> Completion:
        ...


@runtime_checkable
class VaultPort(Protocol):
    """Encryption-at-rest for customer model keys."""

    def encrypt(self, plaintext: str) -> str: ...
    def decrypt(self, ciphertext: str) -> str: ...


@runtime_checkable
class EvaluatorPort(Protocol):
    """With/without-skill evaluation of one skill suite on one model."""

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
        ...
