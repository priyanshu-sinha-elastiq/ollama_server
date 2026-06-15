"""KV cache warmth tracking.

The Ollama daemon manages the actual transformer KV cache. From this proxy we can:

  - control `keep_alive` (per-request override / per-key default / server default)
  - measure how often consecutive requests land while a model is still resident
    (= the KV cache is still in VRAM and the prompt prefix may be reused)

We track the last-seen timestamp per (model, session) in Redis. A request is
"kv-warm" if the same (model, session) was seen within `kv_warm_window_seconds`.
"""

from __future__ import annotations

import time

from app.config import get_settings
from app.redis_client import get_redis

_settings = get_settings()

_WARM_PREFIX = "kvwarm"


def _warm_key(model: str, session_id: str | None) -> str:
    sid = session_id or "_global_"
    return f"{_WARM_PREFIX}:{model}:{sid}"


async def check_and_mark_warm(model: str, session_id: str | None) -> bool:
    """Return True if this (model, session) was last seen within the warmth window.
    Always updates the last-seen timestamp."""
    r = get_redis()
    key = _warm_key(model, session_id)
    now = int(time.time())
    last_raw = await r.get(key)
    last = int(last_raw) if last_raw else 0
    warm = bool(last) and (now - last) <= _settings.kv_warm_window_seconds
    # refresh with a TTL twice the warm window so stale entries auto-evict
    await r.set(key, now, ex=max(60, _settings.kv_warm_window_seconds * 2))
    return warm


def resolve_keep_alive(header_value: str | None, key_default: str | None) -> str | None:
    """Per-request precedence: header > key default > server default."""
    if header_value:
        return header_value
    if key_default:
        return key_default
    return _settings.default_keep_alive
