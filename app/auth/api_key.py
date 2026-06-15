from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.rbac import has_scope
from app.db.models import ApiKey
from app.db.session import get_session
from app.redis_client import get_redis

KEY_PREFIX = "sk-oll"


def generate_api_key() -> tuple[str, str, str]:
    """Returns (full_key, prefix, hash). Full key shown only once."""
    raw = secrets.token_urlsafe(32)
    full = f"{KEY_PREFIX}-{raw}"
    prefix = full[: len(KEY_PREFIX) + 5]  # e.g. sk-oll-AbcD
    digest = hashlib.sha256(full.encode()).hexdigest()
    return full, prefix, digest


def hash_key(full_key: str) -> str:
    return hashlib.sha256(full_key.encode()).hexdigest()


@dataclass
class AuthContext:
    api_key: ApiKey
    requested_model: str | None = None


async def _check_rate_limit(api_key: ApiKey) -> None:
    if not api_key.rpm_limit:
        return
    r = get_redis()
    window = int(time.time() // 60)
    key = f"rpm:{api_key.id}:{window}"
    count = await r.incr(key)
    if count == 1:
        await r.expire(key, 90)
    if count > api_key.rpm_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": {"message": "rate limit exceeded", "type": "rate_limit_exceeded"}},
        )


async def _check_token_quota(api_key: ApiKey) -> None:
    if not api_key.monthly_token_limit:
        return
    r = get_redis()
    bucket = time.strftime("%Y-%m")
    used_raw = await r.get(f"tok:{api_key.id}:{bucket}")
    used = int(used_raw) if used_raw else 0
    if used >= api_key.monthly_token_limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": {"message": "monthly token quota exceeded", "type": "quota_exceeded"}},
        )


async def record_token_usage(api_key_id, tokens: int) -> None:
    if tokens <= 0:
        return
    r = get_redis()
    bucket = time.strftime("%Y-%m")
    key = f"tok:{api_key_id}:{bucket}"
    await r.incrby(key, tokens)
    # 35-day TTL so monthly bucket survives
    await r.expire(key, 60 * 60 * 24 * 35)


async def require_api_key(
    authorization: str | None = Header(None),
    session: AsyncSession = Depends(get_session),
) -> AuthContext:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"message": "missing bearer token", "type": "invalid_request_error"}},
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1].strip()
    digest = hash_key(token)

    result = await session.execute(select(ApiKey).where(ApiKey.key_hash == digest, ApiKey.active.is_(True)))
    api_key = result.scalar_one_or_none()
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": {"message": "invalid api key", "type": "invalid_request_error"}},
        )

    await _check_rate_limit(api_key)
    await _check_token_quota(api_key)

    return AuthContext(api_key=api_key)


def require_scope(scope: str):
    """Dependency factory: require_api_key + a scope check (null scopes = unrestricted)."""

    async def checker(ctx: AuthContext = Depends(require_api_key)) -> AuthContext:
        if not has_scope(ctx.api_key.scopes, scope):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"error": {"message": f"scope '{scope}' not granted for this key", "type": "permission_error"}},
            )
        return ctx

    return checker


def assert_model_allowed(ctx: AuthContext, model: str) -> None:
    if ctx.api_key.allowed_models and model not in ctx.api_key.allowed_models:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": {"message": f"model {model} not allowed for this key", "type": "permission_error"}},
        )
    ctx.requested_model = model
