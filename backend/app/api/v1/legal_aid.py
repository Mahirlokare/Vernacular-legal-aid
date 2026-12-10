"""NALSA / SLSA preliminary legal-aid eligibility endpoints."""

from fastapi import APIRouter, HTTPException, status

from app.processing.languages import UnsupportedLanguageError
from app.schemas.legal_aid import LegalAidCheckRequest, LegalAidCheckResult
from app.tools.legal_aid_checker import evaluate_legal_aid_eligibility, load_nalsa_rules

router = APIRouter(prefix="/api/v1/legal-aid", tags=["Legal Aid Eligibility"])


@router.get("/rules")
async def get_legal_aid_rules() -> dict:
    return load_nalsa_rules()


@router.post("/check", response_model=LegalAidCheckResult)
async def check_eligibility(req: LegalAidCheckRequest) -> LegalAidCheckResult:
    try:
        return evaluate_legal_aid_eligibility(req)
    except UnsupportedLanguageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
