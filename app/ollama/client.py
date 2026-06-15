from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import orjson

from app.config import get_settings

_settings = get_settings()

_client: httpx.AsyncClient | None = None


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(
            base_url=_settings.ollama_base_url.rstrip("/"),
            timeout=httpx.Timeout(_settings.ollama_timeout, connect=10.0),
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=32),
        )
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


class OllamaError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


async def list_models() -> list[dict]:
    c = get_client()
    resp = await c.get("/api/tags")
    if resp.status_code >= 400:
        raise OllamaError(resp.status_code, resp.text)
    return resp.json().get("models", [])


async def chat_once(payload: dict) -> dict:
    """Non-streaming chat. payload uses Ollama /api/chat schema."""
    c = get_client()
    body = {**payload, "stream": False}
    resp = await c.post("/api/chat", json=body)
    if resp.status_code >= 400:
        raise OllamaError(resp.status_code, resp.text)
    return resp.json()


async def chat_stream(payload: dict) -> AsyncIterator[dict]:
    c = get_client()
    body = {**payload, "stream": True}
    async with c.stream("POST", "/api/chat", json=body) as resp:
        if resp.status_code >= 400:
            text = await resp.aread()
            raise OllamaError(resp.status_code, text.decode("utf-8", errors="replace"))
        async for line in resp.aiter_lines():
            line = line.strip()
            if not line:
                continue
            try:
                yield orjson.loads(line)
            except orjson.JSONDecodeError:
                continue


async def embed(payload: dict) -> dict:
    """payload: {"model": str, "input": str | list[str], ...}"""
    c = get_client()
    resp = await c.post("/api/embed", json=payload)
    if resp.status_code >= 400:
        raise OllamaError(resp.status_code, resp.text)
    return resp.json()


async def show_model(name: str) -> dict[str, Any]:
    c = get_client()
    resp = await c.post("/api/show", json={"name": name})
    if resp.status_code >= 400:
        raise OllamaError(resp.status_code, resp.text)
    return resp.json()
