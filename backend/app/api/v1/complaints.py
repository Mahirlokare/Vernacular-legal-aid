"""Complaint draft generation, editing, and DOCX/PDF export routes."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel

_cmp_logger = logging.getLogger("vernacular_legal_aid.complaints")

from app.core.auth import get_current_owner
from app.core.services import get_storage, load_owned_parsed_document
from app.schemas.complaint import (
    ComplaintDraft,
    ComplaintGenerateRequest,
    ComplaintUpdateRequest,
    ExtractedComplaintFacts,
)
from app.tools.complaint_generator import (
    export_draft_to_docx,
    export_draft_to_pdf,
    extract_candidate_complaint_facts,
    generate_complaint_draft,
    load_complaint_templates,
)

router = APIRouter(prefix="/api/v1/complaints", tags=["Complaint Drafts"])


class ExtractFactsRequest(BaseModel):
    document_id: str
    template_id: str = "consumer_dispute_cpa2019_s35"


@router.get("", response_model=List[ComplaintDraft])
async def list_drafts(owner_id: str = Depends(get_current_owner)) -> List[ComplaintDraft]:
    return get_storage().list_complaint_drafts_by_owner(owner_id)


@router.get("/templates")
async def list_templates() -> dict:
    return {"templates": load_complaint_templates()}


@router.get("/{draft_id}", response_model=ComplaintDraft)
async def get_draft(
    draft_id: str,
    owner_id: str = Depends(get_current_owner),
) -> ComplaintDraft:
    existing = get_storage().get_complaint_draft(draft_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")
    if existing.owner_id != owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return existing


@router.post("/extract-facts", response_model=ExtractedComplaintFacts)
async def extract_facts(
    req: ExtractFactsRequest,
    owner_id: str = Depends(get_current_owner),
) -> ExtractedComplaintFacts:
    parsed = load_owned_parsed_document(req.document_id, owner_id)
    try:
        return extract_candidate_complaint_facts(parsed, template_id=req.template_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        _cmp_logger.exception("extract_facts_failed doc=%s err=%s", req.document_id, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to extract candidate facts from this document.",
        ) from exc


@router.post("/generate", response_model=ComplaintDraft, status_code=status.HTTP_201_CREATED)
async def generate_draft(
    req: ComplaintGenerateRequest,
    owner_id: str = Depends(get_current_owner),
) -> ComplaintDraft:
    if req.document_id:
        load_owned_parsed_document(req.document_id, owner_id)
    try:
        draft = generate_complaint_draft(req, owner_id=owner_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    get_storage().save_complaint_draft(draft)
    return draft


@router.put("/{draft_id}", response_model=ComplaintDraft)
async def update_draft(
    draft_id: str,
    req: ComplaintUpdateRequest,
    owner_id: str = Depends(get_current_owner),
) -> ComplaintDraft:
    storage = get_storage()
    existing = storage.get_complaint_draft(draft_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")
    if existing.owner_id != owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    updated = existing.model_copy(
        update={
            "draft_text": req.draft_text,
            "confirmed_fields": req.confirmed_fields if req.confirmed_fields is not None else existing.confirmed_fields,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    storage.save_complaint_draft(updated)
    return updated


@router.get("/{draft_id}/export")
async def export_draft(
    draft_id: str,
    format: str = Query(default="docx", pattern="^(docx|pdf)$"),
    owner_id: str = Depends(get_current_owner),
) -> Response:
    existing = get_storage().get_complaint_draft(draft_id)
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")
    if existing.owner_id != owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    if format == "pdf":
        data = export_draft_to_pdf(existing)
        media = "application/pdf"
    else:
        data = export_draft_to_docx(existing)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{draft_id}.{format}"'},
    )
