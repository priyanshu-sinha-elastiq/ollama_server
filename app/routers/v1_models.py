from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.auth.api_key import AuthContext, require_scope
from app.auth.rbac import SCOPE_MODELS
from app.ollama.client import OllamaError, list_models

router = APIRouter(prefix="/v1", tags=["models"])


@router.get("/models")
async def models(ctx: AuthContext = Depends(require_scope(SCOPE_MODELS))):
    try:
        upstream = await list_models()
    except OllamaError as e:
        raise HTTPException(status_code=502, detail={"error": {"message": e.message, "type": "upstream_error"}}) from e

    allowed = set(ctx.api_key.allowed_models) if ctx.api_key.allowed_models else None
    out = []
    for m in upstream:
        name = m.get("name") or m.get("model")
        if not name:
            continue
        if allowed and name not in allowed:
            continue
        out.append({"id": name, "object": "model", "created": 0, "owned_by": "ollama"})
    return {"object": "list", "data": out}
