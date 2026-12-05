"""API token auth + console password auth (M7).

Tokens: ``dwt_<32 hex>`` presented as ``Authorization: Bearer ...``.
Stored: only the SHA-256 hash (peppered with the app secret).
Scopes: read | write | admin.

Console passwords: PBKDF2-HMAC-SHA256 with per-user random salt,
stored as ``pbkdf2_sha256$<iterations>$<salt>$<hash>``. Iterations come
from settings so tests can lower the cost.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

from ..config import get_settings

TOKEN_PREFIX = "dwt_"
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def generate_token() -> str:
    """Generate a fresh API token (returned to the caller exactly once)."""
    return TOKEN_PREFIX + secrets.token_hex(16)


def verify_token_format(token: str) -> bool:
    if not token.startswith(TOKEN_PREFIX):
        return False
    body = token[len(TOKEN_PREFIX):]
    return len(body) == 32 and all(c in "0123456789abcdef" for c in body)


def hash_token(token: str, pepper: str | None = None) -> str:
    """Peppered SHA-256 (server secret never leaves the process)."""
    secret = get_settings().secret_key.get_secret_value() if pepper is None else pepper
    return hashlib.sha256((secret + ":" + token).encode()).hexdigest()


def scopes_from_string(scopes: str) -> set[str]:
    return {s.strip() for s in scopes.split(",") if s.strip()}


def has_scope(token_scopes: str, required: str) -> bool:
    return required in scopes_from_string(token_scopes)


# ---------------------------------------------------------------- passwords

def valid_email(email: str) -> bool:
    """Basic RFC-ish email check (shape, not deliverability)."""
    return bool(EMAIL_RE.match(email)) and len(email) <= 320


def hash_password(password: str, iterations: int | None = None) -> str:
    """PBKDF2-HMAC-SHA256 with a fresh random salt."""
    if iterations is None:
        iterations = get_settings().password_iterations
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), iterations
    ).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time verification against a stored hash."""
    try:
        scheme, iters, salt, digest = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), salt.encode(), int(iters)
        ).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, AttributeError):
        return False
