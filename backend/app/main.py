"""FastAPI application entry point for Vernacular Legal Aid & Judgment Simplifier."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.api.v1 import auth, complaints, deadlines, documents, health, legal_aid, qa
from app.config import get_settings
from app.core.privacy import SafeRequestLoggingMiddleware, cleanup_expired_documents, safe_logger
from app.core.services import get_qdrant_store, get_storage


RETENTION_SWEEP_SECONDS = 15 * 60


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Validate security configuration and enforce document retention cleanup on startup."""
    settings = get_settings()
    settings.validate_runtime_security()
    def run_cleanup() -> None:
        try:
            removed = cleanup_expired_documents(get_storage(), get_qdrant_store())
            if removed:
                safe_logger.info("retention_cleanup removed_documents=%s", removed)
        except Exception as exc:
            safe_logger.warning("retention_cleanup skipped reason=%s", type(exc).__name__)

    async def cleanup_periodically() -> None:
        while True:
            await asyncio.sleep(RETENTION_SWEEP_SECONDS)
            run_cleanup()

    run_cleanup()
    sweeper = asyncio.create_task(cleanup_periodically())
    try:
        yield
    finally:
        sweeper.cancel()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    limiter = Limiter(
        key_func=get_remote_address,
        default_limits=[f"{settings.rate_limit_per_minute}/minute"],
    )

    app = FastAPI(
        title="Vernacular Legal Aid & Judgment Simplifier API",
        description=(
            "Document-grounded, citation-verified Indian legal assistance, "
            "judgment simplification, deadline extraction, and preliminary legal-aid checking."
        ),
        version="1.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    app.add_middleware(SafeRequestLoggingMiddleware)
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        # Never expose internal stack traces or sensitive payloads to clients
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred while processing the request."},
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(qa.router)
    app.include_router(deadlines.router)
    app.include_router(legal_aid.router)
    app.include_router(complaints.router)

    return app


app = create_app()
