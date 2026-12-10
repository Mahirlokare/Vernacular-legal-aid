"""Deadline extraction and user-confirmed reminder endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.core.auth import get_current_owner
from app.core.services import get_storage, load_owned_parsed_document
from app.schemas.deadline import DeadlineExtractionResult, ReminderConfirmRequest, ReminderItem
from app.tools.deadline_extractor import extract_deadlines_from_document

router = APIRouter(prefix="/api/v1/deadlines", tags=["Deadlines & Reminders"])


class DeadlineExtractRequest(BaseModel):
    document_id: str


@router.post("/extract", response_model=DeadlineExtractionResult)
async def extract_deadlines(
    req: DeadlineExtractRequest,
    owner_id: str = Depends(get_current_owner),
) -> DeadlineExtractionResult:
    parsed = load_owned_parsed_document(req.document_id, owner_id)
    return extract_deadlines_from_document(parsed)


@router.post("/reminders/confirm", response_model=ReminderItem, status_code=status.HTTP_201_CREATED)
async def confirm_reminder(
    req: ReminderConfirmRequest,
    owner_id: str = Depends(get_current_owner),
) -> ReminderItem:
    if not req.confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit user confirmation (confirmed=true) is required before saving a reminder.",
        )

    # Verify user owns the document before saving reminder
    load_owned_parsed_document(req.document_id, owner_id)

    item = ReminderItem(
        reminder_id=f"rem_{uuid.uuid4().hex[:12]}",
        owner_id=owner_id,
        document_id=req.document_id,
        date_id=req.date_id,
        title=req.title,
        reminder_date=req.reminder_date,
        notes=req.notes,
        confirmed_at=datetime.now(timezone.utc).isoformat(),
    )
    get_storage().save_reminder(item)
    return item


@router.get("/reminders", response_model=List[ReminderItem])
async def list_reminders(
    document_id: Optional[str] = Query(default=None),
    owner_id: str = Depends(get_current_owner),
) -> List[ReminderItem]:
    return get_storage().list_reminders(owner_id=owner_id, document_id=document_id)
