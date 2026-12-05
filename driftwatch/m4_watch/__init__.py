"""M4 - Model-update watch.

Polls provider release feeds, dedupes releases, fans out re-run jobs per org
within the SLA window, and monitors SLA breaches.
"""

from .detector import monitor_sla, process_releases  # noqa: F401
from .feeds import HttpReleaseFeed, Release, StaticReleaseFeed, make_feed  # noqa: F401
from .watcher import watch_once  # noqa: F401
