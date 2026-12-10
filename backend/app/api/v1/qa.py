"""Grounded multilingual Question-Answering API routes."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import get_current_owner
from app.core.services import get_qa_engine, get_storage
from app.processing.languages import UnsupportedLanguageError
from app.schemas.qa import QARequest, QAResponse

router = APIRouter(prefix="/api/v1/qa", tags=["Question Answering"])


@router.post("/ask", response_model=QAResponse)
async def ask_question(
    req: QARequest,
    owner_id: str = Depends(get_current_owner),
) -> QAResponse:
    if req.document_id:
        rec = get_storage().get_document(req.document_id)
        if not rec:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        if rec["owner_id"] != owner_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied to this document.")
        if rec["status"] != "ready":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Document is not ready (status: {rec['status']}).",
            )

    try:
        return get_qa_engine().answer_question(req, owner_id=owner_id)
    except UnsupportedLanguageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
