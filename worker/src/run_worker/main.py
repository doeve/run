"""Worker loop: pop a job id from Redis, run it, write the result back."""
from __future__ import annotations

import os
import signal
import sys

import psycopg
import redis

from .runner import run

QUEUE_KEY = "run:queue"

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://run:run@postgres:5432/run")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

_running = True


def _stop(*_):
    global _running
    _running = False


def log(msg: str) -> None:
    print(msg, flush=True)


def process(conn: psycopg.Connection, job_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "update jobs set status='running', started_at=now() "
            "where id=%s and status='queued' returning language, source, timeout_ms, memory_mb",
            (job_id,),
        )
        row = cur.fetchone()
        conn.commit()
    if row is None:
        return  # already taken or gone
    language, source, timeout_ms, memory_mb = row

    try:
        result = run(language, source, timeout_ms, memory_mb)
    except Exception as exc:  # container/daemon failure -> crashed
        log(f"job {job_id} crashed: {exc}")
        with conn.cursor() as cur:
            cur.execute(
                "update jobs set status='crashed', stderr=%s, finished_at=now() where id=%s",
                (str(exc), job_id),
            )
            conn.commit()
        return

    with conn.cursor() as cur:
        cur.execute(
            "update jobs set status=%s, exit_code=%s, stdout=%s, stderr=%s, "
            "runtime_ms=%s, finished_at=now() where id=%s",
            (result.status, result.exit_code, result.stdout, result.stderr,
             result.runtime_ms, job_id),
        )
        conn.commit()
    log(f"job {job_id} -> {result.status} ({result.runtime_ms}ms)")


def main() -> int:
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    r = redis.from_url(REDIS_URL, decode_responses=True)
    conn = psycopg.connect(DATABASE_URL, autocommit=False)
    log("worker started, waiting for jobs")

    while _running:
        item = r.blpop(QUEUE_KEY, timeout=2)
        if item is None:
            continue
        _, job_id = item
        try:
            process(conn, job_id)
        except Exception as exc:
            log(f"error processing {job_id}: {exc}")
            conn.rollback()

    conn.close()
    log("worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
