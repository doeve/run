"""Prometheus metrics exposed by the API at /metrics."""
from prometheus_client import Counter

jobs_submitted = Counter(
    "run_jobs_submitted_total", "Jobs submitted, by language", ["language"]
)
