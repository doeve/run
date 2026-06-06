"""Async Postgres access via a psycopg connection pool."""
from __future__ import annotations

import os

from psycopg_pool import AsyncConnectionPool

_DSN = os.environ.get(
    "DATABASE_URL", "postgresql://run:run@postgres:5432/run"
)

pool = AsyncConnectionPool(_DSN, min_size=1, max_size=10, open=False)


async def open_pool() -> None:
    await pool.open()
    await pool.wait()


async def close_pool() -> None:
    await pool.close()
