
"""Privacy safeguards: metadata-only safe request logging, retention cleanup, and full document purge."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.core.storage import AppStorage
from app.retrieval.qdrant_store import QdrantStore

safe_logger = logging.getLogger("vernacular_legal_aid.access")
if not safe_logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    safe_logger.addHandler(handler)
    safe_logger.setLevel(logging.INFO)


class SafeRequestLoggingMiddleware(BaseHTTPMiddleware):
    """Logs HTTP method, route path, status, and duration ONLY.

    Never logs request bodies, uploaded file contents, document paragraphs, or user questions.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        safe_logger.info(
            "method=%s path=%s status=%s duration_ms=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response


def purge_document_completely(
    document_id: str,
    owner_id: str,
    storage: AppStorage,
    qstore: QdrantStore,
) -> bool:
    """Delete raw PDF, extracted JSON, Qdrant vectors, and SQLite metadata for a user's document."""
    doc_rec = storage.get_document(document_id)
    if not doc_rec or doc_rec["owner_id"] != owner_id:
        return False

    raw_path = Path(doc_rec["raw_file_path"])
    extracted_path = Path(doc_rec["extracted_json_path"])
    raw_path.unlink(missing_ok=True)
    extracted_path.unlink(missing_ok=True)

    qstore.delete_user_document(document_id=document_id, owner_id=owner_id)
    return storage.delete_document(document_id=document_id, owner_id=owner_id)


def cleanup_expired_documents(storage: AppStorage, qstore: QdrantStore) -> int:
    """Enforce configurable DATA_RETENTION_HOURS by deleting expired documents."""
    settings = get_settings()
    expired = storage.list_expired_documents(settings.data_retention_hours)
    removed = 0
    for rec in expired:
        if purge_document_completely(rec["document_id"], rec["owner_id"], storage, qstore):
            removed += 1
    storage.purge_expired_drafts(settings.data_retention_hours)
    return removed


def is_expired(record: dict) -> bool:
    age = datetime.now(timezone.utc) - datetime.fromisoformat(record["created_at"])
    return age > timedelta(hours=get_settings().data_retention_hours)


def get_privacy_disclosure() -> dict:
    settings = get_settings()
    primary = settings.llm_provider.strip().lower()

    external_providers = []
    if primary == "gemini" and settings.gemini_api_key.strip():
        external_providers.append("gemini (primary)")
    elif primary == "openai" and (
        settings.openai_api_key.strip() or settings.openai_base_url.strip()
    ):
        external_providers.append("openai (primary)")
    elif primary == "groq" and settings.groq_api_key.strip():
        external_providers.append("groq (primary)")

    if primary != "groq" and settings.groq_api_key.strip() and primary in {
        "gemini", "openai"
    }:
        external_providers.append("groq (fallback)")

    uses_external_llm = bool(external_providers)
    provider_description = ", ".join(external_providers) if uses_external_llm else "none"

    return {
        "retention_hours": settings.data_retention_hours,
        "max_upload_mb": settings.max_upload_mb,
        "logs_sensitive_content": False,
        "owner_isolation_enabled": True,
        "external_llm_provider": provider_description,
        "sends_passages_to_external_api": uses_external_llm,
        "disclosure_message": (
            f"Uploaded PDFs and extracted text are isolated per session and retained for up to "
            f"{settings.data_retention_hours} hours unless deleted earlier by you. "
            + (
                f"Document passages, summary sections and your questions may be sent (for answers, "
                f"translation and summary review) to the configured external LLM provider(s): "
                f"{provider_description}. If the primary provider fails, the fallback provider may "
                "process the same request. Each provider's own data retention policy applies."
                if uses_external_llm
                else "No external LLM provider is configured. AI-generated responses use the application's local/offline fallback mechanisms."
            )
        ),
    }