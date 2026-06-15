from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import orjson

from app.auth.api_key import record_token_usage
from app.db.models import RequestLog
from app.db.session import SessionLocal
from app.redis_client import get_redis

LIVE_FEED_CHANNEL = "live:requests"


@dataclass
class RecordedRequest:
    api_key_id: uuid.UUID | None
    endpoint: str
    model: str
    status_code: int = 200
    cache_hit: bool = False
    streamed: bool = False
    kv_warm: bool = False
    keep_alive: str | None = None
    session_id: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    ttft_ms: float | None = None
    request_body: dict | None = None
    response_body: dict | None = None
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def _truncate_for_storage(value: Any, max_chars: int = 8000) -> Any:
    """Avoid storing huge prompts/responses verbatim."""
    if value is None:
        return None
    try:
        as_bytes = orjson.dumps(value)
    except (TypeError, orjson.JSONEncodeError):
        return {"_unserializable": str(type(value))}
    if len(as_bytes) <= max_chars:
        return value
    return {"_truncated": True, "preview": as_bytes[:max_chars].decode("utf-8", errors="replace")}


async def record_request(rec: RecordedRequest) -> None:
    log = RequestLog(
        api_key_id=rec.api_key_id,
        endpoint=rec.endpoint,
        model=rec.model,
        status_code=rec.status_code,
        cache_hit=rec.cache_hit,
        streamed=rec.streamed,
        kv_warm=rec.kv_warm,
        keep_alive=rec.keep_alive,
        session_id=rec.session_id,
        prompt_tokens=rec.prompt_tokens,
        completion_tokens=rec.completion_tokens,
        total_tokens=rec.total_tokens,
        latency_ms=rec.latency_ms,
        ttft_ms=rec.ttft_ms,
        request_body=_truncate_for_storage(rec.request_body),
        response_body=_truncate_for_storage(rec.response_body),
        error=rec.error,
    )
    async with SessionLocal() as session:
        session.add(log)
        await session.commit()
        await session.refresh(log)
        log_id = str(log.id)

    if rec.api_key_id and not rec.cache_hit:
        # Cache hits don't consume model tokens; still record requests in rate stats.
        await record_token_usage(rec.api_key_id, rec.total_tokens)

    # Live feed (websocket subscribers)
    payload = {
        "id": log_id,
        "api_key_id": str(rec.api_key_id) if rec.api_key_id else None,
        "endpoint": rec.endpoint,
        "model": rec.model,
        "status_code": rec.status_code,
        "cache_hit": rec.cache_hit,
        "streamed": rec.streamed,
        "kv_warm": rec.kv_warm,
        "keep_alive": rec.keep_alive,
        "session_id": rec.session_id,
        "prompt_tokens": rec.prompt_tokens,
        "completion_tokens": rec.completion_tokens,
        "total_tokens": rec.total_tokens,
        "latency_ms": rec.latency_ms,
        "ttft_ms": rec.ttft_ms,
        "error": rec.error,
        "created_at": datetime.utcnow().isoformat() + "Z",
    }
    try:
        await get_redis().publish(LIVE_FEED_CHANNEL, orjson.dumps(payload).decode("utf-8"))
    except Exception:
        pass  # never fail a request because the live feed broke
