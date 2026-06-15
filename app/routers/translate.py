"""Translation between OpenAI-style and Ollama-style schemas."""

from __future__ import annotations

from typing import Any

from app.schemas.openai import ChatCompletionRequest


def openai_chat_to_ollama(
    req: ChatCompletionRequest,
    keep_alive: str | None = None,
    num_ctx: int | None = None,
) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if num_ctx is not None:
        options["num_ctx"] = num_ctx
    if req.temperature is not None:
        options["temperature"] = req.temperature
    if req.top_p is not None:
        options["top_p"] = req.top_p
    if req.max_tokens is not None:
        options["num_predict"] = req.max_tokens
    if req.stop is not None:
        options["stop"] = req.stop if isinstance(req.stop, list) else [req.stop]
    if req.seed is not None:
        options["seed"] = req.seed
    if req.presence_penalty is not None:
        options["presence_penalty"] = req.presence_penalty
    if req.frequency_penalty is not None:
        options["frequency_penalty"] = req.frequency_penalty

    messages = []
    for m in req.messages:
        content = m.content if isinstance(m.content, str) else ""
        if isinstance(m.content, list):
            # OpenAI multimodal content array → concat text parts
            parts = []
            for p in m.content:
                if isinstance(p, dict) and p.get("type") == "text":
                    parts.append(p.get("text", ""))
            content = "\n".join(parts)
        msg: dict[str, Any] = {"role": m.role, "content": content or ""}
        if m.tool_calls:
            msg["tool_calls"] = m.tool_calls
        messages.append(msg)

    payload: dict[str, Any] = {"model": req.model, "messages": messages}
    if options:
        payload["options"] = options
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    if req.response_format and req.response_format.get("type") == "json_object":
        payload["format"] = "json"
    if req.tools:
        payload["tools"] = req.tools
    return payload


def ollama_chat_to_openai(resp: dict, model: str, completion_id: str) -> dict:
    msg = resp.get("message") or {}
    prompt_tokens = resp.get("prompt_eval_count", 0)
    completion_tokens = resp.get("eval_count", 0)
    done_reason = resp.get("done_reason") or "stop"
    finish_reason = {"length": "length", "stop": "stop"}.get(done_reason, "stop")

    choice_msg = {
        "role": "assistant",
        "content": msg.get("content", ""),
    }
    if msg.get("tool_calls"):
        choice_msg["tool_calls"] = msg["tool_calls"]

    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": int(resp.get("created_at_unix") or 0) or _now(),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": choice_msg,
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


def ollama_chunk_to_openai_delta(chunk: dict, model: str, completion_id: str, first: bool) -> dict:
    msg = chunk.get("message") or {}
    delta: dict[str, Any] = {}
    if first:
        delta["role"] = "assistant"
    if msg.get("content"):
        delta["content"] = msg["content"]
    if msg.get("tool_calls"):
        delta["tool_calls"] = msg["tool_calls"]
    finish_reason = None
    if chunk.get("done"):
        done_reason = chunk.get("done_reason") or "stop"
        finish_reason = {"length": "length", "stop": "stop"}.get(done_reason, "stop")
    return {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": _now(),
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }


def _now() -> int:
    import time

    return int(time.time())
