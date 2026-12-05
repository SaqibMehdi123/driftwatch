"""Worker service (M3 ops): claims jobs from the durable queue and executes
them through the module pipeline. Stateless between jobs; crash-safe (stale
claims are requeued; retries back off exponentially; dead letters emit events).

Run standalone (``driftwatch worker``) or embedded (``await run_worker(...)``).
"""

from .jobs import HANDLERS  # noqa: F401
from .service import run_worker, tick_once  # noqa: F401
