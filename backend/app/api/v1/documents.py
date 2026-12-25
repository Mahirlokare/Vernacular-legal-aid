"""Document upload, status, summary, original paragraphs, export, and deletion endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.ai_core.summarizer import summarize_parsed_document
from app.config import get_settings
from app.core.auth import get_current_owner
from app.core.privacy import purge_document_completely
from app.core.services import get_qdrant_store, get_storage, load_owned_parsed_document
from app.ingestion.pdf_parser import parse_pdf_document
from app.ingestion.validator import FileValidationError, validate_pdf_bytes
from app.processing.chunker import chunk_parsed_document
from app.processing.languages import UnsupportedLanguageError, validate_language
from app.schemas.document import ExtractedParagraph, ProcessingStatus
from app.schemas.qa import StructuredSummary

router = APIRouter(prefix="/api/v1/documents", tags=["Documents"])


class DocumentUploadResponse(BaseModel):
    document_id: str
    filename: str
    status: ProcessingStatus
    page_count: int = 0
    ocr_pages: List[int] = []
    failed_pages: List[int] = []
    warnings: List[str] = []
    message: str


class DocumentStatusResponse(BaseModel):
    document_id: str
    filename: str
    status: ProcessingStatus
    page_count: int
    ocr_pages: List[int]
    failed_pages: List[int] = []
    warnings: List[str] = []
    error_message: Optional[str] = None
    created_at: str


def _process_uploaded_pdf(
    content: bytes,
    filename: str,
    document_id: str,
    owner_id: str,
    raw_path: Path,
    json_path: Path,
) -> None:
    storage = get_storage()
    qstore = get_qdrant_store()
    try:
        parsed = parse_pdf_document(
            content=content,
            filename=filename,
            document_id=document_id,
            raw_save_path=raw_path,
            extracted_json_path=json_path,
        )
        if not parsed.has_usable_text:
            err_msg = "; ".join(e.message for e in parsed.errors) or "No usable text extracted."
            storage.update_document_status(
                document_id=document_id,
                status=ProcessingStatus.FAILED,
                page_count=parsed.page_count,
                ocr_pages=parsed.ocr_pages,
                failed_pages=parsed.failed_pages,
                warnings=parsed.warnings,
                error_message=err_msg,
            )
            return

        chunks = chunk_parsed_document(parsed)
        qstore.index_user_chunks(chunks, owner_id=owner_id)
        if storage.get_document(document_id) is None:
            # Deleted while processing: leave nothing behind.
            raw_path.unlink(missing_ok=True)
            json_path.unlink(missing_ok=True)
            qstore.delete_user_document(document_id=document_id, owner_id=owner_id)
            return
        storage.update_document_status(
            document_id=document_id,
            status=ProcessingStatus.READY,
            page_count=parsed.page_count,
            ocr_pages=parsed.ocr_pages,
            failed_pages=parsed.failed_pages,
            warnings=parsed.warnings,
            error_message=None,
        )
    except Exception as exc:
        storage.update_document_status(
            document_id=document_id,
            status=ProcessingStatus.FAILED,
            error_message=f"Processing failed ({type(exc).__name__}). Please try uploading the PDF again.",
        )


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    async_mode: bool = Query(default=False, description="Process asynchronously in background if true."),
    owner_id: str = Depends(get_current_owner),
) -> DocumentUploadResponse:
    # Read at most one byte past the limit so oversized files are not loaded whole.
    content = await file.read(get_settings().max_upload_bytes + 1)
    try:
        safe_name = validate_pdf_bytes(content, filename=file.filename or "document.pdf")
    except FileValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    settings = get_settings()
    doc_id = f"doc_{uuid.uuid4().hex[:12]}"
    owner_dir = settings.storage_dir / "users" / owner_id
    raw_path = owner_dir / "raw" / f"{doc_id}_{safe_name}"
    json_path = owner_dir / "processed" / f"{doc_id}.json"

    storage = get_storage()
    storage.create_document(
        document_id=doc_id,
        owner_id=owner_id,
        filename=safe_name,
        file_size_bytes=len(content),
        raw_file_path=str(raw_path),
        extracted_json_path=str(json_path),
        status=ProcessingStatus.PROCESSING,
    )

    if async_mode:
        background_tasks.add_task(
            _process_uploaded_pdf,
            content,
            safe_name,
            doc_id,
            owner_id,
            raw_path,
            json_path,
        )
        return DocumentUploadResponse(
            document_id=doc_id,
            filename=safe_name,
            status=ProcessingStatus.PROCESSING,
            message="Document accepted for background processing. Poll /status for completion.",
        )

    await run_in_threadpool(_process_uploaded_pdf, content, safe_name, doc_id, owner_id, raw_path, json_path)
    rec = storage.get_document(doc_id)
    assert rec is not None
    if rec["status"] == ProcessingStatus.FAILED.value:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=rec["error_message"] or "No usable text could be extracted from this PDF document.",
        )

    return DocumentUploadResponse(
        document_id=doc_id,
        filename=safe_name,
        status=ProcessingStatus.READY,
        page_count=rec["page_count"],
        ocr_pages=rec["ocr_pages"],
        failed_pages=rec.get("failed_pages", []),
        warnings=rec.get("warnings", []),
        message="Document parsed, structure-chunked, and indexed successfully.",
    )


@router.get("", response_model=List[DocumentStatusResponse])
async def list_my_documents(owner_id: str = Depends(get_current_owner)) -> List[DocumentStatusResponse]:
    storage = get_storage()
    rows = storage.list_documents_by_owner(owner_id)
    return [
        DocumentStatusResponse(
            document_id=r["document_id"],
            filename=r["filename"],
            status=ProcessingStatus(r["status"]),
            page_count=r["page_count"],
            ocr_pages=r["ocr_pages"],
            failed_pages=r.get("failed_pages", []),
            warnings=r.get("warnings", []),
            error_message=r.get("error_message"),
            created_at=r["created_at"],
        )
        for r in rows
    ]


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(document_id: str, owner_id: str = Depends(get_current_owner)) -> DocumentStatusResponse:
    rec = get_storage().get_document(document_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if rec["owner_id"] != owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return DocumentStatusResponse(
        document_id=rec["document_id"],
        filename=rec["filename"],
        status=ProcessingStatus(rec["status"]),
        page_count=rec["page_count"],
        ocr_pages=rec["ocr_pages"],
        failed_pages=rec.get("failed_pages", []),
        warnings=rec.get("warnings", []),
        error_message=rec.get("error_message"),
        created_at=rec["created_at"],
    )


@router.get("/{document_id}/summary", response_model=StructuredSummary)
async def get_document_summary(
    document_id: str,
    language: str = Query(default="en"),
    owner_id: str = Depends(get_current_owner),
) -> StructuredSummary:
    try:
        validate_language(language)
    except UnsupportedLanguageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    parsed = load_owned_parsed_document(document_id, owner_id)
    return summarize_parsed_document(parsed, target_language=language.strip().lower())


@router.get("/{document_id}/paragraphs", response_model=List[ExtractedParagraph])
async def get_document_paragraphs(
    document_id: str,
    page: Optional[int] = Query(default=None, ge=1),
    owner_id: str = Depends(get_current_owner),
) -> List[ExtractedParagraph]:
    parsed = load_owned_parsed_document(document_id, owner_id)
    if page is not None:
        return [p for p in parsed.paragraphs if p.page_number == page]
    return parsed.paragraphs


@router.get("/{document_id}/paragraphs/{paragraph_id}", response_model=ExtractedParagraph)
async def get_single_paragraph(
    document_id: str,
    paragraph_id: str,
    owner_id: str = Depends(get_current_owner),
) -> ExtractedParagraph:
    parsed = load_owned_parsed_document(document_id, owner_id)
    for p in parsed.paragraphs:
        if p.paragraph_id == paragraph_id:
            return p
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paragraph not found.")


@router.get("/{document_id}/export-summary")
async def export_summary_text(
    document_id: str,
    language: str = Query(default="en"),
    owner_id: str = Depends(get_current_owner),
) -> Response:
    try:
        validate_language(language)
    except UnsupportedLanguageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    parsed = load_owned_parsed_document(document_id, owner_id)
    summary = summarize_parsed_document(parsed, target_language=language.strip().lower())
    lines = [f"STRUCTURED SUMMARY — {parsed.filename} (Document ID: {document_id})", ""]
    for sec in summary.sections:
        lines.append(f"## {sec.title}")
        lines.append(sec.translated_content or sec.content)
        if sec.translated_content and sec.translated_content != sec.content:
            lines.append(f"[Original English]: {sec.content}")
        if sec.citations:
            refs = ", ".join(f"Page {c.page_number} ({c.paragraph_id})" for c in sec.citations)
            lines.append(f"Sources: {refs}")
        lines.append("")
    lines.append("DISCLAIMER:")
    for item in summary.disclaimer.items:
        lines.append(f"- {item}")

    body = "\n".join(lines).encode("utf-8")
    return Response(
        content=body,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{document_id}_summary.txt"'},
    )


@router.delete("/{document_id}")
async def delete_document(document_id: str, owner_id: str = Depends(get_current_owner)) -> dict:
    rec = get_storage().get_document(document_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if rec["owner_id"] != owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    deleted = purge_document_completely(document_id, owner_id, get_storage(), get_qdrant_store())
    return {"deleted": deleted, "document_id": document_id}
