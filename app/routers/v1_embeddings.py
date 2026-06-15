from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Header, HTTPException

from app.analytics.recorder import RecordedRequest, record_request
from app.analytics.tokens import count_text_tokens
from app.auth.api_key import AuthContext, assert_model_allowed, require_scope
from app.auth.rbac import SCOPE_EMBEDDINGS
from app.cache.cache import build_cache_key, cache_get, cache_set, resolve_ttl
from app.cache.kv import check_and_mark_warm, resolve_keep_alive
from app.ollama.client import OllamaError, embed
from app.schemas.openai import EmbeddingRequest

router = APIRouter(prefix="/v1", tags=["embeddings"])


@router.post("/embeddings")
async def create_embeddings(
    body: EmbeddingRequest,
    ctx: AuthContext = Depends(require_scope(SCOPE_EMBEDDINGS)),
    x_cache_ttl: str | None = Header(None, alias="X-Cache-TTL"),
    x_keep_alive: str | None = Header(None, alias="X-Keep-Alive"),
    x_session_id: str | None = Header(None, alias="X-Session-ID"),
):
    assert_model_allowed(ctx, body.model)
    inputs = body.input if isinstance(body.input, list) else [body.input]
    start = time.perf_counter()
    ttl = resolve_ttl(x_cache_ttl, ctx.api_key.cache_ttl_override)
    keep_alive = resolve_keep_alive(x_keep_alive, ctx.api_key.keep_alive_default)
    kv_warm = await check_and_mark_warm(body.model, x_session_id)

    # ---- Lookup cache per-item; collect misses for a batch call --------------------
    embeddings: list[list[float] | None] = [None] * len(inputs)
    per_item_keys: list[str] = []
    miss_indices: list[int] = []
    miss_inputs: list[str] = []

    if ctx.api_key.cache_enabled:
        for i, text in enumerate(inputs):
            k = build_cache_key("embeddings", {"model": body.model, "input": text})
            per_item_keys.append(k)
            cached = await cache_get(k)
            if cached is not None and "embedding" in cached:
                embeddings[i] = cached["embedding"]
            else:
                miss_indices.append(i)
                miss_inputs.append(text)
    else:
        per_item_keys = ["" for _ in inputs]
        miss_indices = list(range(len(inputs)))
        miss_inputs = list(inputs)

    cache_hits = len(inputs) - len(miss_indices)

    # ---- Single upstream call with the missing batch ------------------------------
    if miss_inputs:
        try:
            embed_payload: dict = {"model": body.model, "input": miss_inputs}
            if keep_alive is not None:
                embed_payload["keep_alive"] = keep_alive
            ollama_resp = await embed(embed_payload)
        except OllamaError as e:
            await record_request(
                RecordedRequest(
                    api_key_id=ctx.api_key.id,
                    endpoint="embeddings",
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
            raise HTTPException(
                status_code=502,
                detail={"error": {"message": e.message, "type": "upstream_error"}},
            ) from e

        new_embs = ollama_resp.get("embeddings") or []
        if len(new_embs) != len(miss_inputs):
            # Some Ollama versions return single "embedding" for single inputs
            if len(miss_inputs) == 1 and ollama_resp.get("embedding"):
                new_embs = [ollama_resp["embedding"]]
        for src_i, vec in zip(miss_indices, new_embs, strict=False):
            embeddings[src_i] = vec
            if ttl and ttl > 0 and ctx.api_key.cache_enabled:
                await cache_set(per_item_keys[src_i], {"embedding": vec}, ttl=ttl)

    # If anything still None, fail loudly
    if any(e is None for e in embeddings):
        raise HTTPException(
            status_code=502,
            detail={"error": {"message": "embedding count mismatch from upstream", "type": "upstream_error"}},
        )

    prompt_tokens = sum(count_text_tokens(t) for t in inputs)
    latency_ms = (time.perf_counter() - start) * 1000

    response = {
        "object": "list",
        "data": [{"object": "embedding", "embedding": e, "index": i} for i, e in enumerate(embeddings)],
        "model": body.model,
        "usage": {"prompt_tokens": prompt_tokens, "total_tokens": prompt_tokens},
    }

    await record_request(
        RecordedRequest(
            api_key_id=ctx.api_key.id,
            endpoint="embeddings",
            model=body.model,
            status_code=200,
            cache_hit=(cache_hits == len(inputs)),
            kv_warm=kv_warm,
            keep_alive=keep_alive,
            session_id=x_session_id,
            prompt_tokens=prompt_tokens if miss_inputs else 0,  # only count miss-tokens against quota
            latency_ms=latency_ms,
            request_body=body.model_dump(exclude_none=True),
            response_body={"object": "list", "n": len(inputs), "cache_hits": cache_hits},
        )
    )
    return response
