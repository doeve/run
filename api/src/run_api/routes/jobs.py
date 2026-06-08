"""Submission API: create, fetch, list jobs."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from psycopg.rows import dict_row

from ..db import pool
from ..metrics import jobs_submitted
from ..queue import enqueue
from ..schemas import Job, JobCreate, JobCreated, JobListItem

router = APIRouter(prefix="/api/v1", tags=["jobs"])


@router.post("/jobs", response_model=JobCreated, status_code=202)
async def create_job(payload: JobCreate) -> JobCreated:
    err = payload.validate_language()
    if err:
        raise HTTPException(status_code=400, detail=err)

    async with pool.connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                """
                insert into jobs (language, source, stdin, timeout_ms, memory_mb)
                values (%(language)s, %(source)s, %(stdin)s, %(timeout_ms)s, %(memory_mb)s)
                returning id, status
                """,
                payload.model_dump(),
            )
            row = await cur.fetchone()

    await enqueue(str(row["id"]))
    jobs_submitted.labels(language=payload.language).inc()
    return JobCreated(id=row["id"], status=row["status"])


@router.get("/jobs/{job_id}", response_model=Job)
async def get_job(job_id: UUID) -> Job:
    async with pool.connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                """
                select id, language, status, exit_code, stdout, stderr,
                       runtime_ms, created_at, started_at, finished_at
                from jobs where id = %s
                """,
                (job_id,),
            )
            row = await cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="job not found")
    return Job(**row)


@router.get("/jobs", response_model=list[JobListItem])
async def list_jobs(limit: int = Query(default=20, ge=1, le=100)) -> list[JobListItem]:
    async with pool.connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                """
                select id, language, status, exit_code, runtime_ms, created_at
                from jobs order by created_at desc limit %s
                """,
                (limit,),
            )
            rows = await cur.fetchall()
    return [JobListItem(**r) for r in rows]
