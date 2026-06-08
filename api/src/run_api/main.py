"""FastAPI application entry point."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_client import make_asgi_app

from .db import close_pool, open_pool, pool
from .queue import close as close_queue
from .routes import catalog, jobs


@asynccontextmanager
async def lifespan(app: FastAPI):
    await open_pool()
    yield
    await close_queue()
    await close_pool()


app = FastAPI(title="run", description="Code execution sandbox", lifespan=lifespan)

app.include_router(jobs.router)
app.include_router(catalog.router)
app.mount("/metrics", make_asgi_app())


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
async def readyz() -> dict[str, str]:
    async with pool.connection() as conn:
        await conn.execute("select 1")
    return {"status": "ready"}
