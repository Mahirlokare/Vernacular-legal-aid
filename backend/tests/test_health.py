"""Phase 1 tests: FastAPI health diagnostics, token expiry, security checks, and retention cleanup."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.auth import issue_session_token, verify_session_token
from app.core.privacy import cleanup_expired_documents
from app.core.storage import AppStorage
from app.main import app
from app.retrieval.qdrant_store import QdrantStore
from qdrant_client import QdrantClient


def test_health_endpoints() -> None:
    client = TestClient(app)
    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["service"] == "vernacular-legal-aid"
        assert "providers" in body
        assert "degraded_reasons" in body
        assert body["readiness"] in {"ready", "ready_local_neural", "degraded_offline"}


def test_session_token_expiry_and_tamper_rejection() -> None:
    oid, valid_tok = issue_session_token(owner_id="usr_test_abc", ttl_hours=1)
    assert oid == "usr_test_abc"
    assert verify_session_token(valid_tok) == "usr_test_abc"

    # Expired token rejected
    _, expired_tok = issue_session_token(owner_id="usr_test_expired", ttl_hours=-1)
    with pytest.raises(HTTPException) as exc:
        verify_session_token(expired_tok)
    assert exc.value.status_code == 401
    assert "expired" in exc.value.detail.lower()

    # Tampered token rejected
    parts = valid_tok.split(".")
    tampered = f"{parts[0]}.{int(parts[1]) + 9999}.{parts[2]}"
    with pytest.raises(HTTPException) as exc2:
        verify_session_token(tampered)
    assert exc2.value.status_code == 401


def test_production_secret_fail_closed() -> None:
    weak_cfg = Settings(app_env="production", app_secret_key="dev-secret-key-change-in-production")
    with pytest.raises(RuntimeError):
        weak_cfg.validate_runtime_security()

    strong_cfg = Settings(app_env="production", app_secret_key="a-very-long-production-secret-key-12345")
    strong_cfg.validate_runtime_security()


def test_retention_cleanup_deletes_expired_documents(tmp_path) -> None:
    db_path = tmp_path / "ret.db"
    st = AppStorage(db_path=db_path)
    qs = QdrantStore(client=QdrantClient(":memory:"))
    raw_f = tmp_path / "raw.pdf"
    json_f = tmp_path / "ext.json"
    raw_f.write_bytes(b"%PDF-1.4\n")
    json_f.write_text("{}", encoding="utf-8")

    st.create_document("doc_old", "usr_1", "old.pdf", 10, str(raw_f), str(json_f))
    removed = cleanup_expired_documents(st, qs)
    # 24h retention shouldn't remove fresh doc
    assert removed == 0
    assert st.get_document("doc_old") is not None

    # Backdate created_at beyond 24h
    with st._connect() as conn:
        conn.execute("UPDATE documents SET created_at = '2020-01-01T00:00:00+00:00' WHERE document_id = 'doc_old'")

    removed_after = cleanup_expired_documents(st, qs)
    assert removed_after == 1
    assert st.get_document("doc_old") is None
    assert not raw_f.exists()
