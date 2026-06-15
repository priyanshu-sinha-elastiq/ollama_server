from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator

import orjson
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.analytics.recorder import RecordedRequest, record_request
from app.analytics.tokens import count_messages_tokens, count_text_tokens
from app.auth.api_key import AuthContext, assert_model_allowed, require_scope
from app.auth.rbac import SCOPE_CHAT
from app.cache.cache import build_cache_key, cache_get, cache_set, resolve_ttl
from app.cache.kv import check_and_mark_warm, resolve_keep_alive
from app.ollama.client import OllamaError, chat_once, chat_stream
from app.routers.translate import (
    ollama_chat_to_openai,
    ollama_chunk_to_openai_delta,
    openai_chat_to_ollama,
)
from app.schemas.openai import ChatCompletionRequest

router = APIRouter(prefix="/v1", tags=["chat"])


def _new_completion_id() -> str:
    return f"chatcmpl-{uuid.uuid4().hex[:24]}"


@router.post("/chat/completions")
async def chat_completions(
    request: Request,
    body: ChatCompletionRequest,
    ctx: AuthContext = Depends(require_scope(SCOPE_CHAT)),
    x_cache_ttl: str | None = Header(None, alias="X-Cache-TTL"),
    x_keep_alive: str | None = Header(None, alias="X-Keep-Alive"),
    x_session_id: str | None = Header(None, alias="X-Session-ID"),
    x_num_ctx: str | None = Header(None, alias="X-Num-Ctx"),
):
    assert_model_allowed(ctx, body.model)

    completion_id = _new_completion_id()
    start = time.perf_counter()
    keep_alive = resolve_keep_alive(x_keep_alive, ctx.api_key.keep_alive_default)
    num_ctx = int(x_num_ctx) if x_num_ctx and x_num_ctx.isdigit() else None
    payload = openai_chat_to_ollama(body, keep_alive=keep_alive, num_ctx=num_ctx)
    # cache_key must be stable across keep_alive variation — exclude it from the key payload
    cache_key = build_cache_key("chat.completions", {k: v for k, v in payload.items() if k != "keep_alive"})
    ttl = resolve_ttl(x_cache_ttl, ctx.api_key.cache_ttl_override)
    kv_warm = await check_and_mark_warm(body.model, x_session_id or (body.user if hasattr(body, "user") else None))

    # ---- Cache lookup (only non-stream, or replay full as stream) -----------------------
    if ctx.api_key.cache_enabled:
        cached = await cache_get(cache_key)
        if cached is not None:
            latency_ms = (time.perf_counter() - start) * 1000
            if body.stream:
                await record_request(
                    RecordedRequest(
                        api_key_id=ctx.api_key.id,
                        endpoint="chat.completions",
                        model=body.model,
                        status_code=200,
                        cache_hit=True,
                        streamed=True,
                        kv_warm=kv_warm,
                        keep_alive=keep_alive,
                        session_id=x_session_id,
                        prompt_tokens=cached.get("usage", {}).get("prompt_tokens", 0),
                        completion_tokens=cached.get("usage", {}).get("completion_tokens", 0),
                        latency_ms=latency_ms,
                        request_body=body.model_dump(exclude_none=True),
                        response_body=cached,
                    )
                )
                return StreamingResponse(
                    _replay_as_stream(cached, completion_id, body.model),
                    media_type="text/event-stream",
                    headers={"X-Cache": "HIT", "X-KV-Warm": str(kv_warm).lower()},
                )
            await record_request(
                RecordedRequest(
                    api_key_id=ctx.api_key.id,
                    endpoint="chat.completions",
                    model=body.model,
                    status_code=200,
                    cache_hit=True,
                    streamed=False,
                    kv_warm=kv_warm,
                    keep_alive=keep_alive,
                    session_id=x_session_id,
                    prompt_tokens=cached.get("usage", {}).get("prompt_tokens", 0),
                    completion_tokens=cached.get("usage", {}).get("completion_tokens", 0),
                    latency_ms=latency_ms,
                    request_body=body.model_dump(exclude_none=True),
                    response_body=cached,
                )
            )
            # Refresh the id so each call has a unique completion id
            cached_with_id = {**cached, "id": completion_id, "created": int(time.time())}
            return cached_with_id

    # ---- Streaming ---------------------------------------------------------------------
    if body.stream:
        return StreamingResponse(
            _live_stream(payload, body, ctx, completion_id, cache_key, ttl, start, kv_warm, keep_alive, x_session_id),
            media_type="text/event-stream",
            headers={
                "X-Cache": "MISS",
                "X-KV-Warm": str(kv_warm).lower(),
                "Cache-Control": "no-cache",
            },
        )

    # ---- Non-streaming -----------------------------------------------------------------
    try:
        ollama_resp = await chat_once(payload)
    except OllamaError as e:
        await record_request(
            RecordedRequest(
                api_key_id=ctx.api_key.id,
                endpoint="chat.completions",
                model=body.model,
                status_code=e.status_code if e.status_code >= 400 else 502,
                error=e.message[:1000],
                kv_warm=kv_warm,
                keep_alive=keep_alive,
                session_id=x_session_id,
                latency_ms=(time.perf_counter() - start) * 1000,
                request_body=body.model_dump(exclude_none=True),
            )
        )
        raise HTTPException(status_code=502, detail={"error": {"message": e.message, "type": "upstream_error"}}) from e

    openai_resp = ollama_chat_to_openai(ollama_resp, body.model, completion_id)
    latency_ms = (time.perf_counter() - start) * 1000

    if ttl and ttl > 0 and ctx.api_key.cache_enabled:
        await cache_set(cache_key, openai_resp, ttl=ttl)

    await record_request(
        RecordedRequest(
            api_key_id=ctx.api_key.id,
            endpoint="chat.completions",
            model=body.model,
            status_code=200,
            cache_hit=False,
            streamed=False,
            kv_warm=kv_warm,
            keep_alive=keep_alive,
            session_id=x_session_id,
            prompt_tokens=openai_resp["usage"]["prompt_tokens"],
            completion_tokens=openai_resp["usage"]["completion_tokens"],
            latency_ms=latency_ms,
            request_body=body.model_dump(exclude_none=True),
            response_body=openai_resp,
        )
    )

    return openai_resp


async def _live_stream(
    payload: dict,
    body: ChatCompletionRequest,
    ctx: AuthContext,
    completion_id: str,
    cache_key: str,
    ttl: int | None,
    start: float,
    kv_warm: bool,
    keep_alive: str | None,
    session_id: str | None,
) -> AsyncIterator[bytes]:
    accumulated_content: list[str] = []
    prompt_tokens = 0
    completion_tokens = 0
    ttft_ms: float | None = None
    first = True
    final_chunk: dict | None = None
    try:
        async for chunk in chat_stream(payload):
            if ttft_ms is None:
                ttft_ms = (time.perf_counter() - start) * 1000
            delta = ollama_chunk_to_openai_delta(chunk, body.model, completion_id, first)
            first = False
            if (msg := chunk.get("message")) and msg.get("content"):
                accumulated_content.append(msg["content"])
            if chunk.get("done"):
                prompt_tokens = chunk.get("prompt_eval_count", 0)
                completion_tokens = chunk.get("eval_count", 0)
                final_chunk = chunk
            yield b"data: " + orjson.dumps(delta) + b"\n\n"
        yield b"data: [DONE]\n\n"
    except OllamaError as e:
        err = {"error": {"message": e.message, "type": "upstream_error"}}
        yield b"data: " + orjson.dumps(err) + b"\n\n"
        yield b"data: [DONE]\n\n"
        await record_request(
            RecordedRequest(
                api_key_id=ctx.api_key.id,
                endpoint="chat.completions",
                model=body.model,
                status_code=502,
                error=e.message[:1000],
                streamed=True,
                kv_warm=kv_warm,
                keep_alive=keep_alive,
                session_id=session_id,
                latency_ms=(time.perf_counter() - start) * 1000,
                ttft_ms=ttft_ms,
                request_body=body.model_dump(exclude_none=True),
            )
        )
        return

    full_text = "".join(accumulated_content)
    if not prompt_tokens:
        prompt_tokens = count_messages_tokens([m.model_dump() for m in body.messages])
    if not completion_tokens:
        completion_tokens = count_text_tokens(full_text)

    finalized = {
        "id": completion_id,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": body.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": full_text},
                "finish_reason": (final_chunk or {}).get("done_reason", "stop"),
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }

    if ttl and ttl > 0 and ctx.api_key.cache_enabled:
        await cache_set(cache_key, finalized, ttl=ttl)

    await record_request(
        RecordedRequest(
            api_key_id=ctx.api_key.id,
            endpoint="chat.completions",
            model=body.model,
            status_code=200,
            cache_hit=False,
            streamed=True,
            kv_warm=kv_warm,
            keep_alive=keep_alive,
            session_id=session_id,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=(time.perf_counter() - start) * 1000,
            ttft_ms=ttft_ms,
            request_body=body.model_dump(exclude_none=True),
            response_body=finalized,
        )
    )


async def _replay_as_stream(cached: dict, completion_id: str, model: str) -> AsyncIterator[bytes]:
    """Stream a previously cached complete response as SSE chunks."""
    content = (cached.get("choices") or [{}])[0].get("message", {}).get("content", "")
    # Initial role chunk
    yield b"data: " + orjson.dumps(
        {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": model,
            "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
        }
    ) + b"\n\n"
    # Single content chunk (cached replay doesn't need fake word-by-word)
    if content:
        yield b"data: " + orjson.dumps(
            {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": int(time.time()),
                "model": model,
                "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": None}],
            }
        ) + b"\n\n"
    yield b"data: " + orjson.dumps(
        {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
    ) + b"\n\n"
    yield b"data: [DONE]\n\n"
