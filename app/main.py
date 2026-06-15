from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.batch.worker import batch_worker_loop
from app.config import get_settings
from app.db.init_db import init_db
from app.ollama.client import close_client
from app.redis_client import close_redis
from app.routers import admin, v1_batches, v1_chat, v1_embeddings, v1_models, ws

settings = get_settings()

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
log = logging.getLogger("ollama_server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(batch_worker_loop(stop_event), name="batch-worker")
    log.info("ollama-server started on %s:%d", settings.host, settings.port)
    try:
        yield
    finally:
        stop_event.set()
        worker_task.cancel()
        try:
            await worker_task
        except (asyncio.CancelledError, Exception):
            pass
        await close_client()
        await close_redis()


app = FastAPI(
    title="Ollama Server",
    description="OpenAI-compatible Ollama proxy with caching, batching, streaming, and analytics.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(v1_chat.router)
app.include_router(v1_embeddings.router)
app.include_router(v1_models.router)
app.include_router(v1_batches.router)
app.include_router(admin.router)
app.include_router(ws.router)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/")
async def root():
    return JSONResponse(
        {
            "name": "ollama-server",
            "openai_compatible": True,
            "endpoints": [
                "/v1/chat/completions",
                "/v1/embeddings",
                "/v1/models",
                "/v1/batches",
                "/admin/*",
                "/admin/ws/live",
            ],
        }
    )
