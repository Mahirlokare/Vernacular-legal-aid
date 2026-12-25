"""SQLite persistence layer for document metadata, user-confirmed reminders, and complaint drafts."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.schemas.complaint import ComplaintDraft
from app.schemas.deadline import ReminderItem
from app.schemas.document import ProcessingStatus


class AppStorage:
    """Thread-safe SQLite storage helper."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path or get_settings().sqlite_db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 0,
                    raw_file_path TEXT NOT NULL,
                    extracted_json_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    ocr_pages_json TEXT NOT NULL DEFAULT '[]',
                    failed_pages_json TEXT NOT NULL DEFAULT '[]',
                    warnings_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                )
                """
            )
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(documents)").fetchall()}
            if "failed_pages_json" not in cols:
                conn.execute("ALTER TABLE documents ADD COLUMN failed_pages_json TEXT NOT NULL DEFAULT '[]'")
            if "warnings_json" not in cols:
                conn.execute("ALTER TABLE documents ADD COLUMN warnings_json TEXT NOT NULL DEFAULT '[]'")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    reminder_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    date_id TEXT,
                    title TEXT NOT NULL,
                    reminder_date TEXT NOT NULL,
                    notes TEXT NOT NULL DEFAULT '',
                    confirmed_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS complaint_drafts (
                    draft_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    document_id TEXT,
                    template_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def create_document(
        self,
        document_id: str,
        owner_id: str,
        filename: str,
        file_size_bytes: int,
        raw_file_path: str,
        extracted_json_path: str,
        status: ProcessingStatus = ProcessingStatus.PROCESSING,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    document_id, owner_id, filename, file_size_bytes, page_count,
                    raw_file_path, extracted_json_path, status, created_at
                ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    owner_id,
                    filename,
                    file_size_bytes,
                    raw_file_path,
                    extracted_json_path,
                    status.value,
                    now,
                ),
            )

    def update_document_status(
        self,
        document_id: str,
        status: ProcessingStatus,
        page_count: Optional[int] = None,
        ocr_pages: Optional[List[int]] = None,
        failed_pages: Optional[List[int]] = None,
        warnings: Optional[List[str]] = None,
        error_message: Optional[str] = None,
    ) -> None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT page_count, ocr_pages_json, failed_pages_json, warnings_json FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
            if not row:
                return
            pg = page_count if page_count is not None else int(row["page_count"])
            ocr_json = json.dumps(ocr_pages) if ocr_pages is not None else row["ocr_pages_json"]
            failed_json = json.dumps(failed_pages) if failed_pages is not None else row["failed_pages_json"]
            warnings_json = json.dumps(warnings) if warnings is not None else row["warnings_json"]
            conn.execute(
                """
                UPDATE documents
                SET status = ?, page_count = ?, ocr_pages_json = ?, failed_pages_json = ?, warnings_json = ?, error_message = ?
                WHERE document_id = ?
                """,
                (status.value, pg, ocr_json, failed_json, warnings_json, error_message, document_id),
            )

    def get_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE document_id = ?",
                (document_id,),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["ocr_pages"] = json.loads(d.pop("ocr_pages_json", "[]"))
        d["failed_pages"] = json.loads(d.pop("failed_pages_json", "[]"))
        d["warnings"] = json.loads(d.pop("warnings_json", "[]"))
        return d

    def list_documents_by_owner(self, owner_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE owner_id = ? ORDER BY created_at DESC",
                (owner_id,),
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["ocr_pages"] = json.loads(d.pop("ocr_pages_json", "[]"))
            d["failed_pages"] = json.loads(d.pop("failed_pages_json", "[]"))
            d["warnings"] = json.loads(d.pop("warnings_json", "[]"))
            out.append(d)
        return out

    def delete_document(self, document_id: str, owner_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM documents WHERE document_id = ? AND owner_id = ?",
                (document_id, owner_id),
            )
            conn.execute(
                "DELETE FROM reminders WHERE document_id = ? AND owner_id = ?",
                (document_id, owner_id),
            )
            conn.execute(
                "DELETE FROM complaint_drafts WHERE document_id = ? AND owner_id = ?",
                (document_id, owner_id),
            )
            return cur.rowcount > 0

    def purge_expired_drafts(self, retention_hours: int) -> int:
        """Drafts hold personal facts, so they follow the same retention period."""
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=retention_hours)).isoformat()
        with self._connect() as conn:
            return conn.execute("DELETE FROM complaint_drafts WHERE updated_at < ?", (cutoff,)).rowcount

    def list_expired_documents(self, retention_hours: int) -> List[Dict[str, Any]]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=retention_hours)).isoformat()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE created_at < ?",
                (cutoff,),
            ).fetchall()
        return [dict(r) for r in rows]

    def save_reminder(self, item: ReminderItem) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO reminders (
                    reminder_id, owner_id, document_id, date_id, title, reminder_date, notes, confirmed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.reminder_id,
                    item.owner_id,
                    item.document_id,
                    item.date_id,
                    item.title,
                    item.reminder_date,
                    item.notes,
                    item.confirmed_at,
                ),
            )

    def list_reminders(self, owner_id: str, document_id: Optional[str] = None) -> List[ReminderItem]:
        with self._connect() as conn:
            if document_id:
                rows = conn.execute(
                    "SELECT * FROM reminders WHERE owner_id = ? AND document_id = ? ORDER BY reminder_date ASC",
                    (owner_id, document_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM reminders WHERE owner_id = ? ORDER BY reminder_date ASC",
                    (owner_id,),
                ).fetchall()
        return [ReminderItem(**dict(r)) for r in rows]

    def save_complaint_draft(self, draft: ComplaintDraft) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO complaint_drafts (
                    draft_id, owner_id, document_id, template_id, title, payload_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    draft.draft_id,
                    draft.owner_id,
                    draft.document_id,
                    draft.template_id,
                    draft.title,
                    draft.model_dump_json(),
                    draft.updated_at,
                ),
            )

    def get_complaint_draft(self, draft_id: str) -> Optional[ComplaintDraft]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM complaint_drafts WHERE draft_id = ?",
                (draft_id,),
            ).fetchone()
        if not row:
            return None
        return ComplaintDraft.model_validate_json(row["payload_json"])

    def list_complaint_drafts_by_owner(self, owner_id: str) -> List[ComplaintDraft]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM complaint_drafts WHERE owner_id = ? ORDER BY updated_at DESC",
                (owner_id,),
            ).fetchall()
        return [ComplaintDraft.model_validate_json(row["payload_json"]) for row in rows]
