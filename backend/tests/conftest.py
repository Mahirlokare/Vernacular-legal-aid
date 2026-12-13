"""Pytest fixtures isolating storage, SQLite, and Qdrant paths away from live project data."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

import pytest


@pytest.fixture(scope="session", autouse=True)
def isolated_test_storage(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Redirect storage/sqlite/qdrant directories into a clean temporary directory for tests."""
    root = tmp_path_factory.mktemp("nyayasetu_test_storage")
    storage_dir = root / "storage"
    qdrant_dir = storage_dir / "qdrant"
    sqlite_path = storage_dir / "app.db"
    storage_dir.mkdir(parents=True, exist_ok=True)
    qdrant_dir.mkdir(parents=True, exist_ok=True)

    prev = {
        "STORAGE_DIR": os.environ.get("STORAGE_DIR"),
        "SQLITE_DB_PATH": os.environ.get("SQLITE_DB_PATH"),
        "QDRANT_LOCAL_PATH": os.environ.get("QDRANT_LOCAL_PATH"),
        "QDRANT_MODE": os.environ.get("QDRANT_MODE"),
        "EMBEDDING_PROVIDER": os.environ.get("EMBEDDING_PROVIDER"),
        "RERANKER_PROVIDER": os.environ.get("RERANKER_PROVIDER"),
        "TRANSLATION_PROVIDER": os.environ.get("TRANSLATION_PROVIDER"),
        "LLM_PROVIDER": os.environ.get("LLM_PROVIDER"),
    }
    os.environ["STORAGE_DIR"] = str(storage_dir)
    os.environ["SQLITE_DB_PATH"] = str(sqlite_path)
    os.environ["QDRANT_LOCAL_PATH"] = str(qdrant_dir)
    os.environ["QDRANT_MODE"] = "local"
    os.environ["EMBEDDING_PROVIDER"] = "local_lightweight"
    os.environ["RERANKER_PROVIDER"] = "heuristic"
    os.environ["TRANSLATION_PROVIDER"] = "glossary_fallback"
    os.environ["LLM_PROVIDER"] = "extractive_grounded"

    from app.config import get_settings
    from app.core.services import get_qdrant_store, get_storage
    from app.retrieval.embeddings import reset_embedding_provider_cache

    get_settings.cache_clear()
    reset_embedding_provider_cache()
    get_storage.cache_clear()
    get_qdrant_store.cache_clear()

    yield root

    try:
        store = get_qdrant_store()
        store.client.close()
    except Exception:
        pass

    get_qdrant_store.cache_clear()
    get_storage.cache_clear()
    get_settings.cache_clear()

    for key, val in prev.items():
        if val is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = val
