"""Tests for Supabase cloud client configuration and payload formatting."""

from __future__ import annotations

import httpx

from app.core.supabase_client import SupabaseCloudClient


def test_supabase_client_unconfigured_guard() -> None:
    client = SupabaseCloudClient(supabase_url="", service_role_key="")
    assert client.is_configured is False


def test_supabase_client_upload_and_upsert_with_mock_transport(monkeypatch) -> None:
    recorded = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append((request.method, str(request.url), request.headers.get("apikey")))
        if request.method == "POST" and "/rest/v1/documents" in str(request.url):
            return httpx.Response(201, json=[{"document_id": "doc_sb_1"}])
        if request.method == "POST" and "/storage/v1/object/" in str(request.url):
            return httpx.Response(200, json={"Key": "legal-documents/u1/doc_sb_1.pdf"})
        return httpx.Response(200, json={})

    transport = httpx.MockTransport(handler)
    orig_post = httpx.post

    def patched_post(url, **kwargs):
        with httpx.Client(transport=transport) as c:
            return c.post(url, **kwargs)

    monkeypatch.setattr(httpx, "post", patched_post)
    client = SupabaseCloudClient(
        supabase_url="https://example.supabase.co",
        service_role_key="sb_secret_test",
        bucket="legal-documents",
    )
    assert client.is_configured is True
    path = client.upload_pdf("u1/doc_sb_1.pdf", b"%PDF-1.4 test")
    assert path == "u1/doc_sb_1.pdf"
    row = client.upsert_document_record({"document_id": "doc_sb_1", "filename": "test.pdf"})
    assert row["document_id"] == "doc_sb_1"
    assert len(recorded) == 2
    monkeypatch.setattr(httpx, "post", orig_post)
