from __future__ import annotations

import hashlib
from typing import Any

import orjson

from app.config import get_settings
from app.redis_client import get_redis

_settings = get_settings()

CACHE_PREFIX = "cache:v1"


def _stable_dumps(payload: Any) -> bytes:
    return orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)


def build_cache_key(endpoint: str, payload: dict) -> str:
    """Stable cache key from endpoint + relevant payload fields.

    Excludes streaming flag, user, and any field that doesn't change the response.
    """
    sanitized = {k: v for k, v in payload.items() if k not in {"stream", "user", "n"}}
    digest = hashlib.sha256(_stable_dumps(sanitized)).hexdigest()
    return f"{CACHE_PREFIX}:{endpoint}:{digest}"


async def cache_get(cache_key: str) -> dict | None:
    if not _settings.cache_enabled:
        return None
    r = get_redis()
    raw = await r.get(cache_key)
    if raw is None:
        return None
    try:
        return orjson.loads(raw)
    except orjson.JSONDecodeError:
        return None


async def cache_set(cache_key: str, value: dict, ttl: int | None = None) -> None:
    if not _settings.cache_enabled:
        return
    r = get_redis()
    ttl = ttl if ttl is not None else _settings.cache_default_ttl
    if ttl <= 0:
        return
    await r.set(cache_key, _stable_dumps(value), ex=ttl)


async def cache_invalidate_prefix(prefix: str = CACHE_PREFIX) -> int:
    r = get_redis()
    deleted = 0
    async for k in r.scan_iter(match=f"{prefix}:*", count=500):
        await r.delete(k)
        deleted += 1
    return deleted


def resolve_ttl(header_value: str | None, key_override: int | None) -> int | None:
    """Per-request override via X-Cache-TTL header (seconds, 0 disables)."""
    if header_value is not None:
        try:
            v = int(header_value)
            return v
        except ValueError:
            pass
    if key_override is not None:
        return key_override
    return _settings.cache_default_ttl
