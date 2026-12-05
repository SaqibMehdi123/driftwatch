"""API dependencies (M7): DB session, auth context, rate limit, pagination.

Auth model:
- org routes: ``Authorization: Bearer dwt_...`` -> own org only (isolation)
- admin routes: ``X-Admin-Key`` header -> cross-org operations
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import repo as r
from .auth import generate_token, has_scope, hash_token
from .metrics import inc
from .ratelimit import RateLimiter, RateLimitExceeded


@dataclass
class AuthContext:
    org_id: str
    token_id: str
    scopes: set[str]
    write: bool
    admin: bool = False
    user_id: str | None = None  # set when the token was minted at login


async def get_session(request: Request) -> AsyncSession:
    """Per-request session from the app-owned database."""
    s: AsyncSession = request.app.state.db.session()
    try:
        yield s
    finally:
        await s.close()


async def require_auth(
    request: Request,
    session: AsyncSession = Depends(get_session),
    authorization: str | None = Header(default=None),
    x_admin_key: str | None = Header(default=None),
) -> AuthContext:
    """Bearer-token auth + DB-backed per-token rate limit."""
    settings = get_settings()
    if x_admin_key and x_admin_key == settings.admin_api_key.get_secret_value():
        # admin callers may act cross-org; org routes take an explicit org_id
        return AuthContext(org_id="", token_id="admin",
                           scopes={"read", "write", "admin"}, write=True, admin=True)

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    row = await r.get_token_by_hash(session, hash_token(token))
    if not row or row.revoked:
        inc("auth_failures")
        raise HTTPException(401, "invalid or revoked token")

    write = request.method not in ("GET", "HEAD", "OPTIONS")
    limiter: RateLimiter = request.app.state.rate_limiter
    try:
        await limiter.check(session, row.id, write=write, when=request.state.now)
    except RateLimitExceeded as e:
        inc("rate_limited")
        raise HTTPException(
            429, "rate limit exceeded",
            headers={"Retry-After": str(int(e.retry_after_s))},
        ) from e

    if write and not has_scope(row.scopes, "write"):
        raise HTTPException(403, "token lacks write scope")
    await r.touch_token(session, row.id, request.state.now)
    # rate-limit counters and token touch are independent of request state:
    # commit immediately so they survive on read routes (which never commit)
    await session.commit()
    inc("auth_ok")
    return AuthContext(org_id=row.org_id, token_id=row.id,
                       scopes={s.strip() for s in row.scopes.split(",")},
                       write=write, admin=False, user_id=row.user_id)


def org_of(auth: AuthContext, org_id: str | None) -> str:
    """Resolve target org: token org wins unless admin specifies one."""
    if auth.admin:
        if not org_id:
            raise HTTPException(400, "admin callers must pass org_id")
        return org_id
    if org_id and org_id != auth.org_id:
        raise HTTPException(403, "cross-org access denied")
    return auth.org_id


async def require_admin(x_admin_key: str | None = Header(default=None)) -> None:
    settings = get_settings()
    if not x_admin_key or x_admin_key != settings.admin_api_key.get_secret_value():
        raise HTTPException(403, "admin key required")


async def require_write(auth: AuthContext = Depends(require_auth)) -> AuthContext:
    if not auth.write:
        raise HTTPException(403, "write scope required")
    return auth


def page_params(
    limit: int = Query(default=50, ge=1),
    offset: int = Query(default=0, ge=0),
) -> dict:
    settings = get_settings()
    return {"limit": min(limit, settings.pagination_max_limit), "offset": offset}


def new_token_pair(name: str = "default", scopes: str = "read,write") -> tuple[str, dict]:
    """Generate (plaintext_once, metadata) for provisioning."""
    token = generate_token()
    return token, {"name": name, "token_hash": hash_token(token), "scopes": scopes}


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else None) or (
        request.client.host if request.client else "unknown"
    )
