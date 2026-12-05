"""M3 - Execution fabric.

Ports (provider-agnostic seams):
- ``SandboxPort``      isolation for executing harness commands
- ``ModelClientPort``  BYOK model completion access (mock/anthropic/openai)
- ``VaultPort``        encryption-at-rest for customer model keys
- ``EvaluatorPort``    the with/without-skill evaluation engine

Implementations selected by settings (local/docker, mock/anthropic/openai).
"""

from .evaluator import BuiltInEvaluator, RunOutcome, evaluate_case  # noqa: F401
from .model_client import (  # noqa: F401
    AnthropicClient,
    MockModelClient,
    OpenAIClient,
    ScriptedBehavior,
    make_model_client,
)
from .ports import (  # noqa: F401
    EvaluatorPort,
    ModelClientPort,
    SandboxPort,
    VaultPort,
)
from .queue import JobQueue  # noqa: F401
from .runner import RunOrchestrator, execute_run  # noqa: F401
from .sandbox import DockerSandbox, LocalProcessSandbox, make_sandbox  # noqa: F401
from .vault import FernetVault, InMemoryVault, make_vault  # noqa: F401
