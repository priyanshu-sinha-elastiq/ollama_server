from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from app.analytics.recorder import LIVE_FEED_CHANNEL
from app.auth.admin import authorize_ws_token
from app.auth.rbac import PERM_LIVE_READ
from app.redis_client import get_redis

log = logging.getLogger("ollama_server.ws")

router = APIRouter()


@router.websocket("/admin/ws/live")
async def live_feed(ws: WebSocket, token: str | None = Query(None)):
    user = await authorize_ws_token(token, PERM_LIVE_READ)
    if user is None:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await ws.accept()
    pubsub = get_redis().pubsub()
    await pubsub.subscribe(LIVE_FEED_CHANNEL)
    try:
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15.0)
            if msg and msg.get("type") == "message":
                await ws.send_text(msg["data"])
            else:
                # heartbeat — keeps proxies from killing the connection
                try:
                    await asyncio.wait_for(ws.send_text('{"_heartbeat":true}'), timeout=5.0)
                except (TimeoutError, RuntimeError):
                    break
    except WebSocketDisconnect:
        pass
    except Exception as e:
        log.warning("live feed ws error: %s", e)
    finally:
        await pubsub.unsubscribe(LIVE_FEED_CHANNEL)
        await pubsub.aclose()
