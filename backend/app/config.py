"""Application settings loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
from typing import List

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Central configuration for the Vernacular Legal Aid backend."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_secret_key: str = "dev-secret-key-change-in-production"
    session_token_ttl_hours: int = 24
    strict_provider_errors: bool = False
    max_upload_mb: int = 15
    data_retention_hours: int = 24
    allowed_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:3001,http://127.0.0.1:3001,"
        "https://nyayasetu.mahirlokare.workers.dev"
    )
    rate_limit_per_minute: int = 60

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    def validate_runtime_security(self) -> None:
        """Fail closed in production if an insecure default secret key is configured."""
        if self.is_production and (
            self.app_secret_key == "dev-secret-key-change-in-production"
            or len(self.app_secret_key.strip()) < 24
        ):
            raise RuntimeError(
                "Insecure APP_SECRET_KEY in production. Set a strong secret (>=24 characters) in environment."
            )

    storage_dir: Path = PROJECT_ROOT / "data" / "storage"
    external_sources_dir: Path = PROJECT_ROOT / "data" / "external_sources"
    sqlite_db_path: Path = PROJECT_ROOT / "data" / "storage" / "app.db"

    qdrant_mode: str = "local"
    qdrant_local_path: Path = PROJECT_ROOT / "data" / "storage" / "qdrant"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""

    embedding_provider: str = "local_lightweight"
    embedding_model: str = "intfloat/multilingual-e5-base"

    reranker_provider: str = "heuristic"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    translation_provider: str = "glossary_fallback"
    nllb_model: str = "facebook/nllb-200-distilled-600M"
    indictrans_en_indic_model: str = "ai4bharat/indictrans2-en-indic-dist-200M"
    indictrans_indic_en_model: str = "ai4bharat/indictrans2-indic-en-dist-200M"

    llm_provider: str = "extractive_grounded"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    openai_api_key: str = ""
    openai_base_url: str = ""
    openai_model: str = "gpt-4o-mini"

    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "qwen/qwen3.8-27b"

    tesseract_cmd: str = ""

    # Supabase Cloud integration (optional for backend when STORAGE_BACKEND=supabase)
    storage_backend: str = "sqlite"  # "sqlite" | "supabase"
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "legal-documents"

    wandb_mode: str = "offline"
    wandb_project: str = "vernacular-legal-aid"

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    settings = Settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.qdrant_local_path.mkdir(parents=True, exist_ok=True)
    return settings
