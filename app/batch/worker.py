"""Background worker that processes BatchJob rows in 'validating' state."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime

from sqlalchemy import func, select, update

from app.analytics.recorder import RecordedRequest, record_request
from app.analytics.tokens import count_messages_tokens, count_text_tokens
from app.cache.cache import build_cache_key, cache_get, cache_set
from app.cache.kv import check_and_mark_warm, resolve_keep_alive
from app.config import get_settings
from app.db.models import BatchJob
from app.db.session import SessionLocal
from app.ollama.client import OllamaError, chat_once, embed
from app.routers.translate import ollama_chat_to_openai, openai_chat_to_ollama
from app.schemas.openai import ChatCompletionRequest

log = logging.getLogger("ollama_server.batch")

_settings = get_settings()
_POLL_INTERVAL = 2.0
_CONCURRENCY = 4


async def _run_chat(item_body: dict, keep_alive: str | None) -> dict:
    req = ChatCompletionRequest.model_validate(item_body)
    payload = openai_chat_to_ollama(req, keep_alive=keep_alive)
    cache_key = build_cache_key("chat.completions", {k: v for k, v in payload.items() if k != "keep_alive"})
    if _settings.cache_enabled:
        cached = await cache_get(cache_key)
        if cached:
            return {**cached, "id": f"chatcmpl-{uuid.uuid4().hex[:24]}"}
    ollama_resp = await chat_once(payload)
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    openai_resp = ollama_chat_to_openai(ollama_resp, req.model, completion_id)
    await cache_set(cache_key, openai_resp, ttl=_settings.cache_default_ttl)
    return openai_resp


async def _run_embeddings(item_body: dict, keep_alive: str | None) -> dict:
    model = item_body["model"]
    input_ = item_body["input"]
    inputs = input_ if isinstance(input_, list) else [input_]
    payload: dict = {"model": model, "input": inputs}
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    ollama_resp = await embed(payload)
    embs = ollama_resp.get("embeddings") or ([ollama_resp["embedding"]] if ollama_resp.get("embedding") else [])
    prompt_tokens = sum(count_text_tokens(t) for t in inputs)
    return {
        "object": "list",
        "data": [{"object": "embedding", "embedding": e, "index": i} for i, e in enumerate(embs)],
        "model": model,
        "usage": {"prompt_tokens": prompt_tokens, "total_tokens": prompt_tokens},
    }


async def _execute_item(item: dict, keep_alive: str | None) -> dict:
    url = item.get("url")
    body = item.get("body") or {}
    custom_id = item.get("custom_id")
    start = time.perf_counter()
    try:
        if url == "/v1/chat/completions":
            result = await _run_chat(body, keep_alive)
            endpoint_kind = "chat.completions"
            model = body.get("model", "?")
            pt = result.get("usage", {}).get("prompt_tokens", 0) or count_messages_tokens(body.get("messages", []))
            ct = result.get("usage", {}).get("completion_tokens", 0)
        elif url == "/v1/embeddings":
            result = await _run_embeddings(body, keep_alive)
            endpoint_kind = "embeddings"
            model = body.get("model", "?")
            pt = result.get("usage", {}).get("prompt_tokens", 0)
            ct = 0
        else:
            raise ValueError(f"unsupported url: {url}")
        latency_ms = (time.perf_counter() - start) * 1000
        return {
            "id": f"batch_req_{uuid.uuid4().hex[:16]}",
            "custom_id": custom_id,
            "response": {
                "status_code": 200,
                "request_id": f"req_{uuid.uuid4().hex[:16]}",
                "body": result,
            },
            "error": None,
            "_meta": {"endpoint": endpoint_kind, "model": model, "pt": pt, "ct": ct, "latency_ms": latency_ms},
        }
    except (OllamaError, ValueError, KeyError) as e:
        latency_ms = (time.perf_counter() - start) * 1000
        return {
            "id": f"batch_req_{uuid.uuid4().hex[:16]}",
            "custom_id": custom_id,
            "response": None,
            "error": {"code": "upstream_error", "message": str(e)},
            "_meta": {"endpoint": "?", "model": body.get("model", "?"), "pt": 0, "ct": 0, "latency_ms": latency_ms},
        }


async def _process_job(job_id: str) -> None:
    async with SessionLocal() as session:
        job = await session.get(BatchJob, job_id)
        if not job or job.status != "validating":
            return
        job.status = "in_progress"
        await session.commit()
        api_key_id = job.api_key_id
        endpoint = job.endpoint
        inputs = job.input_lines
        # Look up the key's keep_alive default (kept loaded across the whole batch)
        key_keep_alive: str | None = None
        if api_key_id:
            from app.db.models import ApiKey  # local import avoids circular

            ak = await session.get(ApiKey, api_key_id)
            if ak:
                key_keep_alive = ak.keep_alive_default
    keep_alive = resolve_keep_alive(None, key_keep_alive)

    sem = asyncio.Semaphore(_CONCURRENCY)

    async def _bounded(item):
        async with sem:
            return await _execute_item(item, keep_alive)

    results = await asyncio.gather(*[_bounded(it) for it in inputs])

    failed = sum(1 for r in results if r["error"])
    completed = len(results) - failed

    output_lines = []
    for r in results:
        meta = r.pop("_meta", {})
        output_lines.append(r)
        try:
            kv_warm = await check_and_mark_warm(meta.get("model", "?"), f"batch:{job_id}")
            await record_request(
                RecordedRequest(
                    api_key_id=api_key_id,
                    endpoint=f"batch.{meta.get('endpoint', '?')}",
                    model=meta.get("model", "?"),
                    status_code=200 if not r["error"] else 502,
                    kv_warm=kv_warm,
                    keep_alive=keep_alive,
                    session_id=f"batch:{job_id}",
                    prompt_tokens=meta.get("pt", 0),
                    completion_tokens=meta.get("ct", 0),
                    latency_ms=meta.get("latency_ms", 0.0),
                    request_body=None,
                    response_body=None,
                    error=(r["error"] or {}).get("message") if r["error"] else None,
                )
            )
        except Exception as e:
            log.warning("record_request failed during batch: %s", e)

    async with SessionLocal() as session:
        await session.execute(
            update(BatchJob)
            .where(BatchJob.id == job_id)
            .values(
                status="completed" if failed == 0 else ("completed" if completed > 0 else "failed"),
                completed_count=completed,
                failed_count=failed,
                output_lines=output_lines,
                # use the DB clock so completed_at and created_at (server_default=func.now())
                # share one time source — avoids negative durations from tz/clock skew
                completed_at=func.now(),
            )
        )
        await session.commit()
    log.info("batch %s done: %d ok / %d failed", job_id, completed, failed)


async def batch_worker_loop(stop_event: asyncio.Event) -> None:
    log.info("batch worker started")
    while not stop_event.is_set():
        try:
            async with SessionLocal() as session:
                result = await session.execute(
                    select(BatchJob.id).where(BatchJob.status == "validating").order_by(BatchJob.created_at).limit(1)
                )
                row = result.first()
            if row is None:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=_POLL_INTERVAL)
                except TimeoutError:
                    pass
                continue
            await _process_job(row[0])
        except Exception as e:
            log.exception("batch worker error: %s", e)
            await asyncio.sleep(_POLL_INTERVAL)
    log.info("batch worker stopping")
