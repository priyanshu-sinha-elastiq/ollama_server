from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Integer, case, cast, desc, func, select

from app.auth.admin import get_current_user, issue_token, require_permission
from app.auth.api_key import generate_api_key
from app.auth.passwords import hash_password, verify_password
from app.auth.rbac import (
    ALL_PERMISSIONS,
    ALL_SCOPES,
    PERM_BATCHES_READ,
    PERM_CACHE_FLUSH,
    PERM_KEYS_READ,
    PERM_KEYS_WRITE,
    PERM_REQUESTS_READ,
    PERM_ROLES_READ,
    PERM_ROLES_WRITE,
    PERM_STATS_READ,
    PERM_USERS_READ,
    PERM_USERS_WRITE,
    has_permission,
)
from app.config import get_settings
from app.db.models import ApiKey, BatchJob, RequestLog, Role, User
from app.db.session import get_session
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/admin", tags=["admin"])

_settings = get_settings()


# ---------- Login / identity ------------------------------------------------------------


class LoginBody(BaseModel):
    # username optional for back-compat: a bare {"password": ...} logs in as "admin"
    username: str = "admin"
    password: str


def _user_to_dict(u: User) -> dict[str, Any]:
    return {
        "id": str(u.id),
        "username": u.username,
        "role": u.role_id,
        "permissions": u.role.permissions if u.role else [],
        "active": u.active,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
    }


@router.post("/login")
async def login(body: LoginBody, session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(User).where(User.username == body.username, User.active.is_(True)))
    user = res.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail={"error": {"message": "invalid credentials"}})
    user.last_login_at = datetime.utcnow()
    await session.commit()
    return {"token": issue_token(user), "user": _user_to_dict(user)}


@router.get("/me")
async def me(user: User = Depends(get_current_user)):
    return _user_to_dict(user)


# ---------- Users (RBAC) ----------------------------------------------------------------


class UserCreate(BaseModel):
    username: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(..., min_length=8)
    role: str


class UserUpdate(BaseModel):
    password: str | None = Field(None, min_length=8)
    role: str | None = None
    active: bool | None = None


async def _count_other_active_admins(session: AsyncSession, exclude_user_id: uuid.UUID) -> int:
    """Active users other than `exclude_user_id` whose role grants the global wildcard."""
    res = await session.execute(select(User).where(User.active.is_(True), User.id != exclude_user_id))
    return sum(1 for u in res.scalars() if has_permission(u.role.permissions, "*"))


@router.get("/users", dependencies=[Depends(require_permission(PERM_USERS_READ))])
async def list_users(session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(User).order_by(User.created_at))
    return [_user_to_dict(u) for u in res.scalars()]


@router.post("/users", dependencies=[Depends(require_permission(PERM_USERS_WRITE))])
async def create_user(body: UserCreate, session: AsyncSession = Depends(get_session)):
    if not await session.get(Role, body.role):
        raise HTTPException(status_code=400, detail={"error": {"message": f"unknown role '{body.role}'"}})
    exists = (await session.execute(select(User.id).where(User.username == body.username))).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail={"error": {"message": "username already taken"}})
    u = User(username=body.username, password_hash=hash_password(body.password), role_id=body.role)
    session.add(u)
    await session.commit()
    await session.refresh(u)
    return _user_to_dict(u)


@router.patch("/users/{user_id}")
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    actor: User = Depends(require_permission(PERM_USERS_WRITE)),
    session: AsyncSession = Depends(get_session),
):
    u = await session.get(User, user_id)
    if not u:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    if body.role is not None and not await session.get(Role, body.role):
        raise HTTPException(status_code=400, detail={"error": {"message": f"unknown role '{body.role}'"}})

    demoting = has_permission(u.role.permissions, "*") and (
        body.active is False or (body.role is not None and body.role != u.role_id)
    )
    if demoting and await _count_other_active_admins(session, u.id) == 0:
        raise HTTPException(
            status_code=409, detail={"error": {"message": "cannot demote or deactivate the last admin"}}
        )

    if body.password is not None:
        u.password_hash = hash_password(body.password)
    if body.role is not None:
        u.role_id = body.role
    if body.active is not None:
        u.active = body.active
    await session.commit()
    await session.refresh(u)
    return _user_to_dict(u)


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: uuid.UUID,
    actor: User = Depends(require_permission(PERM_USERS_WRITE)),
    session: AsyncSession = Depends(get_session),
):
    u = await session.get(User, user_id)
    if not u:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    if u.id == actor.id:
        raise HTTPException(status_code=409, detail={"error": {"message": "cannot delete yourself"}})
    if has_permission(u.role.permissions, "*") and await _count_other_active_admins(session, u.id) == 0:
        raise HTTPException(status_code=409, detail={"error": {"message": "cannot delete the last admin"}})
    await session.delete(u)
    await session.commit()
    return {"ok": True}


# ---------- Roles (RBAC) ----------------------------------------------------------------


class RoleCreate(BaseModel):
    id: str = Field(..., min_length=1, max_length=48, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(..., min_length=1, max_length=120)
    description: str | None = None
    permissions: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    permissions: list[str] | None = None


def _role_to_dict(r: Role) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "description": r.description,
        "permissions": r.permissions,
        "built_in": r.built_in,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def _validate_permissions(perms: list[str]) -> None:
    valid = set(ALL_PERMISSIONS) | {"*"} | {f"{p.split(':', 1)[0]}:*" for p in ALL_PERMISSIONS}
    unknown = [p for p in perms if p not in valid]
    if unknown:
        raise HTTPException(status_code=400, detail={"error": {"message": f"unknown permissions: {unknown}"}})


@router.get("/roles", dependencies=[Depends(require_permission(PERM_ROLES_READ))])
async def list_roles(session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(Role).order_by(Role.created_at))
    return [_role_to_dict(r) for r in res.scalars()]


@router.get("/permissions", dependencies=[Depends(require_permission(PERM_ROLES_READ))])
async def list_permissions():
    return {"permissions": ALL_PERMISSIONS, "scopes": ALL_SCOPES}


@router.post("/roles", dependencies=[Depends(require_permission(PERM_ROLES_WRITE))])
async def create_role(body: RoleCreate, session: AsyncSession = Depends(get_session)):
    if await session.get(Role, body.id):
        raise HTTPException(status_code=409, detail={"error": {"message": "role id already exists"}})
    _validate_permissions(body.permissions)
    r = Role(id=body.id, name=body.name, description=body.description, permissions=body.permissions, built_in=False)
    session.add(r)
    await session.commit()
    await session.refresh(r)
    return _role_to_dict(r)


@router.patch("/roles/{role_id}", dependencies=[Depends(require_permission(PERM_ROLES_WRITE))])
async def update_role(role_id: str, body: RoleUpdate, session: AsyncSession = Depends(get_session)):
    r = await session.get(Role, role_id)
    if not r:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    if r.built_in:
        raise HTTPException(status_code=409, detail={"error": {"message": "built-in roles are immutable"}})
    if body.permissions is not None:
        _validate_permissions(body.permissions)
        r.permissions = body.permissions
    if body.name is not None:
        r.name = body.name
    if body.description is not None:
        r.description = body.description
    await session.commit()
    await session.refresh(r)
    return _role_to_dict(r)


@router.delete("/roles/{role_id}", dependencies=[Depends(require_permission(PERM_ROLES_WRITE))])
async def delete_role(role_id: str, session: AsyncSession = Depends(get_session)):
    r = await session.get(Role, role_id)
    if not r:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    if r.built_in:
        raise HTTPException(status_code=409, detail={"error": {"message": "built-in roles cannot be deleted"}})
    in_use = (await session.execute(select(User.id).where(User.role_id == role_id).limit(1))).scalar_one_or_none()
    if in_use:
        raise HTTPException(status_code=409, detail={"error": {"message": "role is assigned to users"}})
    await session.delete(r)
    await session.commit()
    return {"ok": True}


# ---------- API keys -------------------------------------------------------------------


def _validate_scopes(scopes: list[str] | None) -> None:
    if scopes is None:
        return
    unknown = [s for s in scopes if s not in ALL_SCOPES and s != "*"]
    if unknown:
        raise HTTPException(status_code=400, detail={"error": {"message": f"unknown scopes: {unknown}"}})


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    rpm_limit: int | None = None
    monthly_token_limit: int | None = None
    allowed_models: list[str] | None = None
    scopes: list[str] | None = None  # null = all of chat/embeddings/models/batches
    cache_enabled: bool = True
    cache_ttl_override: int | None = None
    keep_alive_default: str | None = None


class ApiKeyUpdate(BaseModel):
    name: str | None = None
    rpm_limit: int | None = None
    monthly_token_limit: int | None = None
    allowed_models: list[str] | None = None
    scopes: list[str] | None = None
    cache_enabled: bool | None = None
    cache_ttl_override: int | None = None
    keep_alive_default: str | None = None
    active: bool | None = None


def _key_to_dict(k: ApiKey, full_key: str | None = None) -> dict[str, Any]:
    out = {
        "id": str(k.id),
        "name": k.name,
        "key_prefix": k.key_prefix,
        "active": k.active,
        "rpm_limit": k.rpm_limit,
        "monthly_token_limit": k.monthly_token_limit,
        "allowed_models": k.allowed_models,
        "scopes": k.scopes,
        "cache_enabled": k.cache_enabled,
        "cache_ttl_override": k.cache_ttl_override,
        "keep_alive_default": k.keep_alive_default,
        "created_at": k.created_at.isoformat() if k.created_at else None,
        "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
    }
    if full_key is not None:
        out["key"] = full_key  # shown only once at create
    return out


@router.get("/keys", dependencies=[Depends(require_permission(PERM_KEYS_READ))])
async def list_keys(session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(ApiKey).order_by(desc(ApiKey.created_at)))
    return [_key_to_dict(k) for k in res.scalars().all()]


@router.post("/keys", dependencies=[Depends(require_permission(PERM_KEYS_WRITE))])
async def create_key(body: ApiKeyCreate, session: AsyncSession = Depends(get_session)):
    _validate_scopes(body.scopes)
    full, prefix, digest = generate_api_key()
    k = ApiKey(
        name=body.name,
        key_prefix=prefix,
        key_hash=digest,
        rpm_limit=body.rpm_limit,
        monthly_token_limit=body.monthly_token_limit,
        allowed_models=body.allowed_models,
        scopes=body.scopes,
        cache_enabled=body.cache_enabled,
        cache_ttl_override=body.cache_ttl_override,
        keep_alive_default=body.keep_alive_default,
    )
    session.add(k)
    await session.commit()
    await session.refresh(k)
    return _key_to_dict(k, full_key=full)


@router.patch("/keys/{key_id}", dependencies=[Depends(require_permission(PERM_KEYS_WRITE))])
async def update_key(key_id: uuid.UUID, body: ApiKeyUpdate, session: AsyncSession = Depends(get_session)):
    k = await session.get(ApiKey, key_id)
    if not k:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    updates = body.model_dump(exclude_unset=True)
    if "scopes" in updates:
        _validate_scopes(updates["scopes"])
    for field, value in updates.items():
        setattr(k, field, value)
    await session.commit()
    await session.refresh(k)
    return _key_to_dict(k)


@router.delete("/keys/{key_id}", dependencies=[Depends(require_permission(PERM_KEYS_WRITE))])
async def delete_key(key_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    k = await session.get(ApiKey, key_id)
    if not k:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    await session.delete(k)
    await session.commit()
    return {"ok": True}


# ---------- Stats ----------------------------------------------------------------------


def _bucket_seconds(bucket: str) -> int:
    return {"minute": 60, "hour": 3600, "day": 86400}.get(bucket, 3600)


@router.get("/stats/overview", dependencies=[Depends(require_permission(PERM_STATS_READ))])
async def stats_overview(
    hours: int = 24,
    session: AsyncSession = Depends(get_session),
):
    since = datetime.utcnow() - timedelta(hours=hours)
    base = select(RequestLog).where(RequestLog.created_at >= since)

    total = (await session.execute(select(func.count()).select_from(base.subquery()))).scalar() or 0
    cache_hits = (
        await session.execute(
            select(func.count()).select_from(base.where(RequestLog.cache_hit.is_(True)).subquery())
        )
    ).scalar() or 0
    kv_warm_hits = (
        await session.execute(
            select(func.count()).select_from(base.where(RequestLog.kv_warm.is_(True)).subquery())
        )
    ).scalar() or 0
    errors = (
        await session.execute(
            select(func.count()).select_from(base.where(RequestLog.status_code >= 400).subquery())
        )
    ).scalar() or 0
    tokens = (
        await session.execute(select(func.coalesce(func.sum(RequestLog.total_tokens), 0)).where(
            RequestLog.created_at >= since
        ))
    ).scalar() or 0
    avg_latency = (
        await session.execute(select(func.coalesce(func.avg(RequestLog.latency_ms), 0)).where(
            RequestLog.created_at >= since
        ))
    ).scalar() or 0.0

    return {
        "window_hours": hours,
        "total_requests": int(total),
        "cache_hits": int(cache_hits),
        "cache_hit_rate": (float(cache_hits) / float(total)) if total else 0.0,
        "kv_warm_hits": int(kv_warm_hits),
        "kv_warm_rate": (float(kv_warm_hits) / float(total)) if total else 0.0,
        "errors": int(errors),
        "total_tokens": int(tokens),
        "avg_latency_ms": float(avg_latency),
    }


@router.get("/stats/timeseries", dependencies=[Depends(require_permission(PERM_STATS_READ))])
async def stats_timeseries(
    hours: int = 24,
    bucket: str = Query("hour", pattern="^(minute|hour|day)$"),
    api_key_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
):
    since = datetime.utcnow() - timedelta(hours=hours)
    bucket_sql = func.date_trunc(bucket, RequestLog.created_at).label("bucket")
    q = (
        select(
            bucket_sql,
            func.count().label("requests"),
            func.coalesce(func.sum(RequestLog.prompt_tokens), 0).label("prompt_tokens"),
            func.coalesce(func.sum(RequestLog.completion_tokens), 0).label("completion_tokens"),
            func.coalesce(func.sum(RequestLog.total_tokens), 0).label("total_tokens"),
            func.coalesce(func.avg(RequestLog.latency_ms), 0).label("avg_latency_ms"),
            func.coalesce(func.sum(cast(RequestLog.cache_hit, Integer)), 0).label("cache_hits"),
            func.coalesce(func.sum(cast(RequestLog.kv_warm, Integer)), 0).label("kv_warm_hits"),
            func.coalesce(func.sum(case((RequestLog.status_code >= 400, 1), else_=0)), 0).label("errors"),
        )
        .where(RequestLog.created_at >= since)
        .group_by(bucket_sql)
        .order_by(bucket_sql)
    )
    if api_key_id:
        q = q.where(RequestLog.api_key_id == api_key_id)
    res = await session.execute(q)
    return [
        {
            "bucket": row.bucket.isoformat() if row.bucket else None,
            "requests": int(row.requests),
            "prompt_tokens": int(row.prompt_tokens),
            "completion_tokens": int(row.completion_tokens),
            "total_tokens": int(row.total_tokens),
            "avg_latency_ms": float(row.avg_latency_ms),
            "cache_hits": int(row.cache_hits or 0),
            "kv_warm_hits": int(row.kv_warm_hits or 0),
            "errors": int(row.errors or 0),
        }
        for row in res
    ]


@router.get("/stats/by-model", dependencies=[Depends(require_permission(PERM_STATS_READ))])
async def stats_by_model(
    hours: int = 24,
    api_key_id: uuid.UUID | None = None,
    session: AsyncSession = Depends(get_session),
):
    since = datetime.utcnow() - timedelta(hours=hours)
    q = (
        select(
            RequestLog.model,
            func.count().label("requests"),
            func.coalesce(func.sum(RequestLog.total_tokens), 0).label("tokens"),
            func.coalesce(func.avg(RequestLog.latency_ms), 0).label("avg_latency_ms"),
            func.coalesce(func.sum(cast(RequestLog.cache_hit, Integer)), 0).label("cache_hits"),
            func.coalesce(func.sum(cast(RequestLog.kv_warm, Integer)), 0).label("kv_warm_hits"),
        )
        .where(RequestLog.created_at >= since)
        .group_by(RequestLog.model)
        .order_by(desc("requests"))
    )
    if api_key_id:
        q = q.where(RequestLog.api_key_id == api_key_id)
    res = await session.execute(q)
    return [
        {
            "model": row.model,
            "requests": int(row.requests),
            "tokens": int(row.tokens),
            "avg_latency_ms": float(row.avg_latency_ms),
            "cache_hits": int(row.cache_hits or 0),
            "kv_warm_hits": int(row.kv_warm_hits or 0),
        }
        for row in res
    ]


@router.get("/stats/by-key", dependencies=[Depends(require_permission(PERM_STATS_READ))])
async def stats_by_key(hours: int = 24, session: AsyncSession = Depends(get_session)):
    since = datetime.utcnow() - timedelta(hours=hours)
    q = (
        select(
            RequestLog.api_key_id,
            func.count().label("requests"),
            func.coalesce(func.sum(RequestLog.total_tokens), 0).label("tokens"),
            func.coalesce(func.avg(RequestLog.latency_ms), 0).label("avg_latency_ms"),
            func.coalesce(func.sum(case((RequestLog.status_code >= 400, 1), else_=0)), 0).label("errors"),
        )
        .where(RequestLog.created_at >= since)
        .group_by(RequestLog.api_key_id)
        .order_by(desc("requests"))
    )
    res = await session.execute(q)
    rows = list(res)
    # Hydrate names
    key_ids = [r.api_key_id for r in rows if r.api_key_id]
    name_map: dict[uuid.UUID, str] = {}
    if key_ids:
        names = await session.execute(select(ApiKey.id, ApiKey.name).where(ApiKey.id.in_(key_ids)))
        name_map = {row.id: row.name for row in names}
    return [
        {
            "api_key_id": str(r.api_key_id) if r.api_key_id else None,
            "name": name_map.get(r.api_key_id) if r.api_key_id else "(anonymous)",
            "requests": int(r.requests),
            "tokens": int(r.tokens),
            "avg_latency_ms": float(r.avg_latency_ms),
            "errors": int(r.errors or 0),
        }
        for r in rows
    ]


# ---------- Requests ------------------------------------------------------------------


@router.get("/requests", dependencies=[Depends(require_permission(PERM_REQUESTS_READ))])
async def list_requests(
    limit: int = 50,
    offset: int = 0,
    api_key_id: uuid.UUID | None = None,
    model: str | None = None,
    only_errors: bool = False,
    session: AsyncSession = Depends(get_session),
):
    q = select(RequestLog).order_by(desc(RequestLog.created_at)).limit(min(limit, 200)).offset(offset)
    if api_key_id:
        q = q.where(RequestLog.api_key_id == api_key_id)
    if model:
        q = q.where(RequestLog.model == model)
    if only_errors:
        q = q.where(RequestLog.status_code >= 400)
    res = await session.execute(q)
    return [
        {
            "id": str(r.id),
            "api_key_id": str(r.api_key_id) if r.api_key_id else None,
            "endpoint": r.endpoint,
            "model": r.model,
            "status_code": r.status_code,
            "cache_hit": r.cache_hit,
            "streamed": r.streamed,
            "kv_warm": r.kv_warm,
            "session_id": r.session_id,
            "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens,
            "total_tokens": r.total_tokens,
            "latency_ms": r.latency_ms,
            "ttft_ms": r.ttft_ms,
            "error": r.error,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in res.scalars()
    ]


@router.get("/requests/{req_id}", dependencies=[Depends(require_permission(PERM_REQUESTS_READ))])
async def get_request(req_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    r = await session.get(RequestLog, req_id)
    if not r:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    return {
        "id": str(r.id),
        "api_key_id": str(r.api_key_id) if r.api_key_id else None,
        "endpoint": r.endpoint,
        "model": r.model,
        "status_code": r.status_code,
        "cache_hit": r.cache_hit,
        "streamed": r.streamed,
        "kv_warm": r.kv_warm,
        "keep_alive": r.keep_alive,
        "session_id": r.session_id,
        "prompt_tokens": r.prompt_tokens,
        "completion_tokens": r.completion_tokens,
        "total_tokens": r.total_tokens,
        "latency_ms": r.latency_ms,
        "ttft_ms": r.ttft_ms,
        "request_body": r.request_body,
        "response_body": r.response_body,
        "error": r.error,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


# ---------- Batches (admin view) ------------------------------------------------------


def _batch_duration_ms(j: BatchJob) -> float | None:
    if j.created_at and j.completed_at:
        ms = (j.completed_at - j.created_at).total_seconds() * 1000
        # guard against legacy rows whose completed_at was written with a skewed clock
        return ms if ms >= 0 else None
    return None


@router.get("/batches", dependencies=[Depends(require_permission(PERM_BATCHES_READ))])
async def list_batches(limit: int = 50, session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(BatchJob).order_by(desc(BatchJob.created_at)).limit(min(limit, 200)))
    jobs = list(res.scalars())
    # hydrate key names
    key_ids = {j.api_key_id for j in jobs if j.api_key_id}
    name_map: dict[uuid.UUID, str] = {}
    if key_ids:
        names = await session.execute(select(ApiKey.id, ApiKey.name).where(ApiKey.id.in_(key_ids)))
        name_map = {row.id: row.name for row in names}
    return [
        {
            "id": j.id,
            "endpoint": j.endpoint,
            "status": j.status,
            "total": j.total,
            "completed": j.completed_count,
            "failed": j.failed_count,
            "api_key_id": str(j.api_key_id) if j.api_key_id else None,
            "api_key_name": name_map.get(j.api_key_id) if j.api_key_id else None,
            "metadata": j.metadata_,
            "error": j.error,
            "duration_ms": _batch_duration_ms(j),
            "created_at": j.created_at.isoformat() if j.created_at else None,
            "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        }
        for j in jobs
    ]


@router.get("/batches/{batch_id}", dependencies=[Depends(require_permission(PERM_BATCHES_READ))])
async def get_batch(batch_id: str, session: AsyncSession = Depends(get_session)):
    j = await session.get(BatchJob, batch_id)
    if not j:
        raise HTTPException(status_code=404, detail={"error": {"message": "not found"}})
    key_name = None
    if j.api_key_id:
        k = await session.get(ApiKey, j.api_key_id)
        key_name = k.name if k else None

    # per-item summary: pair each input line with its output (matched by custom_id)
    out_by_id = {o.get("custom_id"): o for o in (j.output_lines or [])}
    items = []
    for line in j.input_lines or []:
        cid = line.get("custom_id")
        out = out_by_id.get(cid)
        resp = (out or {}).get("response") or {}
        body = resp.get("body") or {}
        usage = body.get("usage") or {}
        preview = None
        if body.get("choices"):
            content = (body["choices"][0].get("message") or {}).get("content") or ""
            preview = content.split("</think>")[-1].strip()[:200] or None
        elif body.get("data"):
            vecs = body["data"]
            dims = len(vecs[0].get("embedding") or []) if vecs else 0
            preview = f"{len(vecs)} embedding vector(s), dim={dims}"
        items.append(
            {
                "custom_id": cid,
                "url": line.get("url"),
                "model": (line.get("body") or {}).get("model"),
                "status_code": resp.get("status_code"),
                "error": (out or {}).get("error"),
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
                "preview": preview,
            }
        )

    return {
        "id": j.id,
        "endpoint": j.endpoint,
        "status": j.status,
        "total": j.total,
        "completed": j.completed_count,
        "failed": j.failed_count,
        "api_key_id": str(j.api_key_id) if j.api_key_id else None,
        "api_key_name": key_name,
        "metadata": j.metadata_,
        "error": j.error,
        "duration_ms": _batch_duration_ms(j),
        "created_at": j.created_at.isoformat() if j.created_at else None,
        "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        "items": items,
        "input_lines": j.input_lines,
        "output_lines": j.output_lines,
    }


# ---------- Cache control -------------------------------------------------------------


@router.post("/cache/flush", dependencies=[Depends(require_permission(PERM_CACHE_FLUSH))])
async def flush_cache():
    from app.cache.cache import cache_invalidate_prefix

    n = await cache_invalidate_prefix()
    return {"deleted": n}
