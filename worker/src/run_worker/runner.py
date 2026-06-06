"""Run one job in a throwaway, hardened Docker container.

The container is created (not started), the source is copied in with put_archive,
then it runs with a wall-clock timeout enforced here (Docker's own timeout
handling is unreliable). Killed + removed afterwards - never reused.
"""
from __future__ import annotations

import io
import tarfile
import time
from dataclasses import dataclass

import docker
from docker.errors import NotFound

from .languages import LANGUAGES

_client = docker.from_env()


@dataclass
class Result:
    status: str          # done | failed | timeout | crashed
    exit_code: int | None
    stdout: str
    stderr: str
    runtime_ms: int


def _tar_source(filename: str, source: str) -> bytes:
    buf = io.BytesIO()
    data = source.encode()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        info = tarfile.TarInfo(name=filename)
        info.size = len(data)
        info.mode = 0o644
        tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def run(language: str, source: str, timeout_ms: int, memory_mb: int) -> Result:
    spec = LANGUAGES[language]
    container = _client.containers.create(
        spec["image"],
        command=spec["cmd"],
        working_dir="/work",
        network_disabled=True,
        mem_limit=f"{memory_mb}m",
        memswap_limit=f"{memory_mb}m",
        nano_cpus=1_000_000_000,        # 1 CPU
        pids_limit=128,
        cap_drop=["ALL"],
        security_opt=["no-new-privileges"],
        user="65534:65534",
        tmpfs={"/tmp": "size=64m,mode=1777"},
        detach=True,
        tty=False,
    )
    try:
        container.put_archive("/work", _tar_source(spec["filename"], source))
        start = time.monotonic()
        container.start()
        try:
            res = container.wait(timeout=timeout_ms / 1000 + 0.5)
            exit_code = res.get("StatusCode")
            status = "done" if exit_code == 0 else "failed"
        except Exception:
            # wall-clock timeout: the API client gave up waiting -> kill it
            try:
                container.kill()
            except NotFound:
                pass
            exit_code = None
            status = "timeout"
        runtime_ms = int((time.monotonic() - start) * 1000)

        stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")
        stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")
        return Result(status, exit_code, stdout, stderr, runtime_ms)
    finally:
        try:
            container.remove(force=True)
        except NotFound:
            pass
