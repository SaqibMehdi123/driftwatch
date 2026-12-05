"""M5 - Drift engine.

Compares runs against approved baselines per dimension, with statistical
significance (z-test on paired pass rates), flake suppression and the
two-strike alert policy. Verdicts: none | minor | major.
"""

from .engine import DriftEngine, VerdictResult, eval_drift  # noqa: F401
from .metrics import dimension_deltas, pass_rate_ztest, significance  # noqa: F401
from .noise import flaky_case_ids, recent_case_history  # noqa: F401
