"""Supabase PostgREST & Storage HTTP adapter for cloud-backed persistence."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

from app.config import get_settings


class SupabaseCloudClient:
    """Lightweight httpx client for Supabase Postgres (PostgREST) and Private Storage."""

    def __init__(
        self,
        supabase_url: Optional[str] = None,
        service_role_key: Optional[str] = None,
        bucket: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (supabase_url or settings.supabase_url).rstrip("/")
        self.service_key = service_role_key or settings.supabase_service_role_key
        self.bucket = bucket or settings.supabase_storage_bucket

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.service_key)

    def _headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        if not self.is_configured:
            raise RuntimeError(
                "Supabase backend is not configured. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env."
            )
        hdrs = {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
        }
        if extra:
            hdrs.update(extra)
        return hdrs

    def upload_pdf(self, object_path: str, pdf_bytes: bytes) -> str:
        """Upload a private PDF into Supabase Storage under owner-scoped path."""
        url = f"{self.base_url}/storage/v1/object/{self.bucket}/{object_path.lstrip('/')}"
        resp = httpx.post(
            url,
            headers=self._headers({"Content-Type": "application/pdf", "x-upsert": "true"}),
            content=pdf_bytes,
            timeout=30.0,
        )
        resp.raise_for_status()
        return object_path

    def delete_pdf(self, object_path: str) -> None:
        url = f"{self.base_url}/storage/v1/object/{self.bucket}/{object_path.lstrip('/')}"
        resp = httpx.delete(url, headers=self._headers(), timeout=15.0)
        if resp.status_code not in (200, 204, 404):
            resp.raise_for_status()

    def upsert_document_record(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base_url}/rest/v1/documents"
        resp = httpx.post(
            url,
            headers=self._headers(
                {
                    "Content-Type": "application/json",
                    "Prefer": "resolution=merge-duplicates,return=representation",
                }
            ),
            json=payload,
            timeout=15.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0] if isinstance(rows, list) and rows else payload

    def upsert_chunks(self, chunk_rows: List[Dict[str, Any]]) -> int:
        if not chunk_rows:
            return 0
        url = f"{self.base_url}/rest/v1/document_chunks"
        resp = httpx.post(
            url,
            headers=self._headers(
                {
                    "Content-Type": "application/json",
                    "Prefer": "resolution=merge-duplicates",
                }
            ),
            json=chunk_rows,
            timeout=30.0,
        )
        resp.raise_for_status()
        return len(chunk_rows)

    def fetch_nalsa_rules(self, publishable_key: Optional[str] = None) -> Dict[str, Any]:
        """Fetch verified NALSA rules from Supabase Postgres public.nalsa_rules."""
        key = publishable_key or self.service_key or get_settings().supabase_publishable_key
        base = self.base_url or get_settings().supabase_url.rstrip("/")
        if not base or not key:
            raise RuntimeError("SUPABASE_URL and key required to fetch NALSA rules.")
        url = f"{base}/rest/v1/nalsa_rules?rule_key=eq.nalsa_default&select=rules_json"
        resp = httpx.get(
            url,
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=15.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        return rows[0]["rules_json"] if rows else {}
