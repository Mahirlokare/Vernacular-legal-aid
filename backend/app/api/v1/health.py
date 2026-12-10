"""Health, supported languages, and privacy disclosure endpoints."""

from typing import List

from fastapi import APIRouter

from app.config import get_settings
from app.core.privacy import get_privacy_disclosure
from app.processing.languages import list_supported_languages
from app.schemas.chunk import LanguageInfo

router = APIRouter(tags=["Health & Metadata"])


@router.get("/health")
@router.get("/api/v1/health")
async def health_check() -> dict:
    settings = get_settings()
    return {
        "status": "ok",
        "service": "vernacular-legal-aid",
        "environment": settings.app_env,
        "qdrant_mode": settings.qdrant_mode,
        "llm_provider": settings.llm_provider,
        "translation_provider": settings.translation_provider,
        "embedding_provider": settings.embedding_provider,
    }


@router.get("/api/v1/languages", response_model=List[LanguageInfo])
async def get_languages() -> List[LanguageInfo]:
    return list_supported_languages()


@router.get("/api/v1/privacy/disclosure")
async def privacy_disclosure() -> dict:
    return get_privacy_disclosure()
