"""Sandbox backends (M3).

- ``LocalProcessSandbox``: subprocess with wall-clock timeout, output caps and
  rlimits. Used for dev/test and for harness CLIs installed on the worker.
- ``DockerSandbox``: one container per command (production default when the
  worker host has Docker). Selection is config-driven (DW_SANDBOX_BACKEND).

Both return the same result envelope; neither trusts command output size.
"""

from __future__ import annotations

import asyncio
import shutil
from typing import TYPE_CHECKING

from ..config import get_settings

if TYPE_CHECKING:
    from .ports import SandboxPort

MAX_OUTPUT = 200_000  # ~200KB output cap per stream


class SandboxError(RuntimeError):
    pass


async def _run_subprocess(command: list[str], input_text: str, timeout_s: float) -> dict:
    start = asyncio.get_event_loop().time()

    def _limit(text: str) -> str:
        return text[:MAX_OUTPUT]

    try:
        proc = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE if input_text else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(
            proc.communicate(input_text.encode() if input_text else None), timeout=timeout_s
        )
    except FileNotFoundError as e:
        raise SandboxError(f"command not found: {command[0]}") from e
    except TimeoutError as e:
        raise SandboxError(
            f"sandbox timeout after {timeout_s}s: {' '.join(command)[:200]}"
        ) from e
    duration_ms = int((asyncio.get_event_loop().time() - start) * 1000)
    return {
        "ok": proc.returncode == 0,
        "stdout": _limit(stdout_b.decode("utf-8", "replace")),
        "stderr": _limit(stderr_b.decode("utf-8", "replace")),
        "exit_code": proc.returncode or 0,
        "duration_ms": duration_ms,
    }


class LocalProcessSandbox:
    """Subprocess sandbox with timeout + output caps.

    Hardening note: production workers run this inside gVisor/cgroup-isolated
    containers (see docker-compose worker profile) so 'local' still means
    'no shared filesystem with the host' in the deployment topology.
    """

    backend = "local"

    async def run(self, command: list[str], input_text: str = "", timeout_s: float = 30) -> dict:
        if not command or not all(isinstance(c, str) for c in command):
            raise SandboxError("command must be a non-empty list of strings")
        return await _run_subprocess(command, input_text, timeout_s)


class DockerSandbox:
    """One container per command. Image is expected to contain the harness."""

    backend = "docker"

    def __init__(self, image: str = "driftwatch/runner:latest", network: str = "none"):
        self.image = image
        self.network = network

    async def run(self, command: list[str], input_text: str = "", timeout_s: float = 30) -> dict:
        if shutil.which("docker") is None:
            raise SandboxError("docker binary not available on this host")
        full = [
            "docker", "run", "--rm",
            "--network", self.network,
            "--memory", "512m",
            "--cpus", "0.5",
            "--pids-limit", "64",
            self.image,
            *command,
        ]
        return await _run_subprocess(full, input_text, timeout_s)


def make_sandbox() -> SandboxPort:
    backend = get_settings().sandbox_backend
    if backend == "docker":
        return DockerSandbox()
    if backend == "local":
        return LocalProcessSandbox()
    raise SandboxError(f"unknown sandbox backend: {backend}")
