"""Warm pool of pre-started, hardened containers + per-job execution.

On startup the worker pre-creates POOL_SIZE idle containers per language (each
just `sleep infinity` with the toolchain available). A job acquires one, the
source is copied in, the code runs via `docker exec` with a wall-clock timeout,
then the container is killed + removed and a fresh idle one takes its place -
never reused. Pre-warming keeps container-create off the hot path.
"""
from __future__ import annotations

import io
import os
import tarfile
import threading
import time
from dataclasses import dataclass

import docker
from docker.errors import NotFound

from .languages import LANGUAGES

_client = docker.from_env()

POOL_SIZE = int(os.environ.get("POOL_SIZE_PER_LANG", "2"))
POOL_LABEL = "run.pool"
DEFAULT_MEM_MB = 256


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


def _create_idle(language: str):
    """A locked-down idle container running sleep infinity."""
    spec = LANGUAGES[language]
    container = _client.containers.create(
        spec["image"],
        command=["sleep", "infinity"],
        working_dir="/work",
        network_disabled=True,
        mem_limit=f"{DEFAULT_MEM_MB}m",
        memswap_limit=f"{DEFAULT_MEM_MB}m",
        nano_cpus=1_000_000_000,        # 1 CPU
        pids_limit=128,
        cap_drop=["ALL"],
        security_opt=["no-new-privileges"],
        user="65534:65534",
        tmpfs={"/tmp": "size=64m,mode=1777"},
        labels={POOL_LABEL: language},
        detach=True,
        tty=False,
    )
    container.start()
    return container


class Pool:
    def __init__(self) -> None:
        self._idle: dict[str, list] = {lang: [] for lang in LANGUAGES}
        self._lock = threading.Lock()

    def cleanup_stale(self) -> None:
        """Remove leftover pool containers from a previous worker run."""
        for c in _client.containers.list(all=True, filters={"label": POOL_LABEL}):
            try:
                c.remove(force=True)
            except NotFound:
                pass

    def warm(self) -> None:
        for lang in LANGUAGES:
            for _ in range(POOL_SIZE):
                self._idle[lang].append(_create_idle(lang))

    def acquire(self, language: str):
        with self._lock:
            if self._idle[language]:
                return self._idle[language].pop()
        return _create_idle(language)        # pool drained -> on-demand

    def replace(self, language: str) -> None:
        try:
            c = _create_idle(language)
            with self._lock:
                self._idle[language].append(c)
        except Exception:
            pass

    def drain(self) -> None:
        with self._lock:
            for containers in self._idle.values():
                for c in containers:
                    try:
                        c.remove(force=True)
                    except NotFound:
                        pass
            self._idle = {lang: [] for lang in LANGUAGES}


def run(pool: Pool, language: str, source: str, timeout_ms: int) -> Result:
    spec = LANGUAGES[language]
    container = pool.acquire(language)
    timed_out = {"v": False}

    def watchdog():
        timed_out["v"] = True
        try:
            container.kill()
        except Exception:
            pass

    try:
        container.put_archive("/work", _tar_source(spec["filename"], source))
        start = time.monotonic()
        timer = threading.Timer(timeout_ms / 1000 + 0.5, watchdog)
        timer.start()
        try:
            exit_code, (out, err) = container.exec_run(
                spec["cmd"], user="65534:65534", workdir="/work", demux=True
            )
        except Exception:
            if not timed_out["v"]:
                raise
            exit_code, out, err = None, b"", b""
        finally:
            timer.cancel()

        runtime_ms = int((time.monotonic() - start) * 1000)
        if timed_out["v"]:
            status, exit_code = "timeout", None
        else:
            status = "done" if exit_code == 0 else "failed"
        stdout = (out or b"").decode(errors="replace")
        stderr = (err or b"").decode(errors="replace")
        return Result(status, exit_code, stdout, stderr, runtime_ms)
    finally:
        try:
            container.remove(force=True)
        except NotFound:
            pass
        threading.Thread(target=pool.replace, args=(language,), daemon=True).start()
