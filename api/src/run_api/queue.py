"""Redis queue. The API pushes job ids onto a list; the worker pops them."""
from __future__ import annotations

import os

import redis.asyncio as redis

QUEUE_KEY = "run:queue"

_REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

client: redis.Redis = redis.from_url(_REDIS_URL, decode_responses=True)


async def enqueue(job_id: str) -> None:
    await client.rpush(QUEUE_KEY, job_id)


async def close() -> None:
    await client.aclose()
