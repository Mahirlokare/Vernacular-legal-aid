"""FastAPI application entry point for Vernacular Legal Aid & Judgment Simplifier."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="Vernacular Legal Aid & Judgment Simplifier API",
        description=(
            "Document-grounded, citation-verified Indian legal assistance "
            "and judgment simplification API."
        ),
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["Health"])
    @app.get("/api/v1/health", tags=["Health"])
    async def health_check() -> dict:
        return {
            "status": "ok",
            "service": "vernacular-legal-aid",
            "environment": settings.app_env,
            "qdrant_mode": settings.qdrant_mode,
            "llm_provider": settings.llm_provider,
            "translation_provider": settings.translation_provider,
            "embedding_provider": settings.embedding_provider,
        }

    return app


app = create_app()
