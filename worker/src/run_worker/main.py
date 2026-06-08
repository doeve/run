"""Worker loop: pop a job id from Redis, run it in the warm pool, save the result.

Exposes Prometheus metrics on :9100 (scraped by prometheus).
"""
from __future__ import annotations

import os
import signal
import sys

import psycopg
import redis
from prometheus_client import Counter, Histogram, start_http_server

from .runner import Pool, run

QUEUE_KEY = "run:queue"
METRICS_PORT = int(os.environ.get("METRICS_PORT", "9100"))

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://run:run@postgres:5432/run")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

jobs_completed = Counter(
    "run_jobs_completed_total", "Jobs finished, by final status", ["status"]
)
job_duration = Histogram("run_job_duration_seconds", "Job execution time")

_running = True


def _stop(*_):
    global _running
    _running = False


def log(msg: str) -> None:
    print(msg, flush=True)


def process(conn: psycopg.Connection, pool: Pool, job_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "update jobs set status='running', started_at=now() "
            "where id=%s and status='queued' returning language, source, timeout_ms",
            (job_id,),
        )
        row = cur.fetchone()
        conn.commit()
    if row is None:
        return  # already taken or gone
    language, source, timeout_ms = row

    try:
        result = run(pool, language, source, timeout_ms)
    except Exception as exc:  # container/daemon failure -> crashed
        log(f"job {job_id} crashed: {exc}")
        jobs_completed.labels(status="crashed").inc()
        with conn.cursor() as cur:
            cur.execute(
                "update jobs set status='crashed', stderr=%s, finished_at=now() where id=%s",
                (str(exc), job_id),
            )
            conn.commit()
        return

    jobs_completed.labels(status=result.status).inc()
    job_duration.observe(result.runtime_ms / 1000)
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

    start_http_server(METRICS_PORT)

    pool = Pool()
    pool.cleanup_stale()
    pool.warm()
    log(f"warm pool ready ({len(pool._idle)} languages)")

    r = redis.from_url(REDIS_URL, decode_responses=True)
    conn = psycopg.connect(DATABASE_URL, autocommit=False)
    log("worker started, waiting for jobs")

    while _running:
        item = r.blpop(QUEUE_KEY, timeout=2)
        if item is None:
            continue
        _, job_id = item
        try:
            process(conn, pool, job_id)
        except Exception as exc:
            log(f"error processing {job_id}: {exc}")
            conn.rollback()

    pool.drain()
    conn.close()
    log("worker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
