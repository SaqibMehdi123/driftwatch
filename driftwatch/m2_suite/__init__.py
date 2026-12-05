"""M2 - Test-suite generation and approval workflow.

Suites follow the AAIF evals/evals.json convention. Cases are drafted
deterministically from the skill manifest and any bundled evals; a human
approval gate converts a draft suite into THE baseline source. Noise is
killed here: nothing runs against production baselines until approved.
"""

from .approval import approve_suite, create_draft, suite_from_skill  # noqa: F401
from .generator import (  # noqa: F401
    DEFAULT_DENY_PATTERNS,
    GENERATOR_VERSION,
    draft_suite,
    generate_cases,
)
