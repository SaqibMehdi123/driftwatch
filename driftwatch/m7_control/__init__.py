"""M7 - Control plane.

FastAPI application factory, token auth, DB-backed rate limiting, event
delivery (webhooks + Slack), operational endpoints and API routes.
Stateless API: safe to run N replicas behind a load balancer (all state lives
in the database; rate limits and queue claims are DB-coordinated).
"""

from .api import create_app, get_app  # noqa: F401
from .auth import generate_token, hash_token, verify_token_format  # noqa: F401
