"""Pydantic v2 request/response shapes for the API."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from .languages import LANGUAGE_IDS


class JobCreate(BaseModel):
    language: str
    source: str = Field(min_length=1, max_length=100_000)
    stdin: str | None = None
    timeout_ms: int = Field(default=5000, ge=100, le=30_000)
    memory_mb: int = Field(default=256, ge=32, le=1024)

    def validate_language(self) -> str | None:
        if self.language not in LANGUAGE_IDS:
            return f"unsupported language: {self.language}"
        return None


class JobCreated(BaseModel):
    id: UUID
    status: str


class Job(BaseModel):
    id: UUID
    language: str
    status: str
    exit_code: int | None = None
    stdout: str | None = None
    stderr: str | None = None
    runtime_ms: int | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class JobListItem(BaseModel):
    id: UUID
    language: str
    status: str
    exit_code: int | None = None
    runtime_ms: int | None = None
    created_at: datetime


class Language(BaseModel):
    id: str
    version: str
    image: str
    ext: str
