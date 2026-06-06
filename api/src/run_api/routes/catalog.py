"""Catalog API: language metadata. Second REST surface required by the brief."""
from __future__ import annotations

from fastapi import APIRouter

from ..languages import LANGUAGES
from ..schemas import Language

router = APIRouter(prefix="/api/v1", tags=["catalog"])


@router.get("/languages", response_model=list[Language])
async def list_languages() -> list[Language]:
    return [Language(**lang) for lang in LANGUAGES]
