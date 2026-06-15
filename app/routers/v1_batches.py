from __future__ import annotations

import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func

from app.auth.api_key import AuthContext, require_scope
from app.auth.rbac import SCOPE_BATCHES
from app.db.models import BatchJob
from app.db.session import SessionLocal
from app.schemas.openai import BatchCreate

router = APIRouter(prefix="/v1", tags=["batches"])


def _to_info(job: BatchJob) -> dict:
    return {
        "id": job.id,
        "object": "batch",
        "endpoint": job.endpoint,
        "status": job.status,
        "created_at": int(job.created_at.timestamp()) if job.created_at else 0,
        "completed_at": int(job.completed_at.timestamp()) if job.completed_at else None,
        "request_counts": {
            "total": job.total,
            "completed": job.completed_count,
            "failed": job.failed_count,
        },
        "metadata": job.metadata_,
        "errors": {"data": [{"message": job.error}]} if job.error else None,
    }


@router.post("/batches", status_code=status.HTTP_201_CREATED)
async def create_batch(body: BatchCreate, ctx: AuthContext = Depends(require_scope(SCOPE_BATCHES))):
    if not body.input:
        raise HTTPException(status_code=400, detail={"error": {"message": "input is empty"}})

    endpoint = body.endpoint or body.input[0].url
    # All items must target the same endpoint (OpenAI's rule).
    for it in body.input:
        if it.url != endpoint:
            raise HTTPException(
                status_code=400,
                detail={"error": {"message": "all items must share the same url/endpoint"}},
            )

    job_id = f"batch_{uuid.uuid4().hex}"
    job = BatchJob(
        id=job_id,
        api_key_id=ctx.api_key.id,
        endpoint=endpoint,
        status="validating",
        total=len(body.input),
        input_lines=[it.model_dump() for it in body.input],
        metadata_=body.metadata,
    )
    async with SessionLocal() as session:
        session.add(job)
        await session.commit()
        await session.refresh(job)
    return _to_info(job)


@router.get("/batches/{batch_id}")
async def retrieve_batch(batch_id: str, ctx: AuthContext = Depends(require_scope(SCOPE_BATCHES))):
    async with SessionLocal() as session:
        job = await session.get(BatchJob, batch_id)
    if not job or (job.api_key_id and job.api_key_id != ctx.api_key.id):
        raise HTTPException(status_code=404, detail={"error": {"message": "batch not found"}})
    return _to_info(job)


@router.get("/batches/{batch_id}/output")
async def retrieve_batch_output(batch_id: str, ctx: AuthContext = Depends(require_scope(SCOPE_BATCHES))):
    """Return the JSONL output lines (one result per input). OpenAI returns a file id;
    we return inline JSONL for simplicity."""
    async with SessionLocal() as session:
        job = await session.get(BatchJob, batch_id)
    if not job or (job.api_key_id and job.api_key_id != ctx.api_key.id):
        raise HTTPException(status_code=404, detail={"error": {"message": "batch not found"}})
    return {"id": batch_id, "output": job.output_lines or []}


@router.post("/batches/{batch_id}/cancel")
async def cancel_batch(batch_id: str, ctx: AuthContext = Depends(require_scope(SCOPE_BATCHES))):
    async with SessionLocal() as session:
        job = await session.get(BatchJob, batch_id)
        if not job or (job.api_key_id and job.api_key_id != ctx.api_key.id):
            raise HTTPException(status_code=404, detail={"error": {"message": "batch not found"}})
        if job.status in {"completed", "failed", "cancelled"}:
            return _to_info(job)
        job.status = "cancelled"
        job.completed_at = func.now()
        await session.commit()
        await session.refresh(job)
    return _to_info(job)
