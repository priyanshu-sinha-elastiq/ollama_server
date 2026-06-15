"""Admin (control-plane) auth: signed tokens for dashboard users + permission checks.

Tokens carry only identity (sub/uid/role); permissions are resolved from the DB on
every request, so role edits and user deactivation take effect immediately.
Token format is unchanged from the original implementation: hex(payload).hmac_sha256.
"""

from __future__ import annotations

import hashlib
import hmac
import time

import orjson
from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import has_permission
from app.config import get_settings
from app.db.models import User
from app.db.session import SessionLocal, get_session

_settings = get_settings()


def _sign(payload: bytes) -> str:
    return hmac.new(_settings.jwt_secret.encode(), payload, hashlib.sha256).hexdigest()


def issue_token(user: User) -> str:
    payload = orjson.dumps(
        {
            "sub": user.username,
            "uid": str(user.id),
            "role": user.role_id,
            "exp": int(time.time()) + _settings.jwt_ttl_seconds,
        }
    )
    return f"{payload.hex()}.{_sign(payload)}"


def verify_token(token: str) -> dict | None:
    """Returns the claims dict if the signature and expiry are valid, else None."""
    try:
        body_hex, sig = token.split(".")
        payload = bytes.fromhex(body_hex)
        if not hmac.compare_digest(_sign(payload), sig):
            return None
        data = orjson.loads(payload)
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except (ValueError, orjson.JSONDecodeError):
        return None


async def resolve_user(claims: dict, session: AsyncSession) -> User | None:
    """Load the (active) user behind a token; permissions come from the joined role."""
    username = claims.get("sub")
    if not username:
        return None
    res = await session.execute(select(User).where(User.username == username, User.active.is_(True)))
    return res.scalar_one_or_none()


def _extract_token(authorization: str | None, admin_token: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return admin_token


def _unauthorized(message: str = "admin auth required") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"error": {"message": message}},
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    authorization: str | None = Header(None),
    admin_token: str | None = Cookie(None),
    session: AsyncSession = Depends(get_session),
) -> User:
    token = _extract_token(authorization, admin_token)
    claims = verify_token(token) if token else None
    if not claims:
        raise _unauthorized()
    user = await resolve_user(claims, session)
    if not user:
        raise _unauthorized("user disabled or not found")
    return user


def require_permission(permission: str):
    """Dependency factory: require an authenticated user whose role grants `permission`."""

    async def checker(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user.role.permissions, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"error": {"message": f"permission '{permission}' required", "type": "permission_error"}},
            )
        return user

    return checker


async def authorize_ws_token(token: str | None, permission: str) -> User | None:
    """Auth for WebSocket query-param tokens (no FastAPI dependency injection)."""
    claims = verify_token(token) if token else None
    if not claims:
        return None
    async with SessionLocal() as session:
        user = await resolve_user(claims, session)
    if not user or not has_permission(user.role.permissions, permission):
        return None
    return user


# ---------- Back-compat shims -------------------------------------------------------------

# Old call sites treated "admin" as a single identity. Keep the names working:
require_admin = require_permission("*")


def verify_admin_token(token: str) -> bool:  # pragma: no cover - legacy
    return verify_token(token) is not None
