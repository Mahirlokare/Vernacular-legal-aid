"""Pydantic schemas for citations and claim-level grounding verification."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class ClaimSupportStatus(str, Enum):
    SUPPORTED = "supported"
    WEAKLY_SUPPORTED = "weakly_supported"
    UNSUPPORTED = "unsupported"


class Citation(BaseModel):
    citation_id: str
    source_document: str
    page_number: int
    paragraph_id: str
    section_reference: Optional[str] = None
    original_source_text: str
    source_url: str = ""
    source_type: str = "user_document"  # "user_document" | "external_legal_source"
    relevance_score: float = 0.0


class ClaimVerification(BaseModel):
    claim_text: str
    status: ClaimSupportStatus
    supporting_citation_ids: List[str] = Field(default_factory=list)
    reason: str = ""


class GroundingReport(BaseModel):
    original_answer: str
    verified_answer: str
    is_grounded: bool
    insufficient_evidence: bool = False
    answer_status: str = "complete"
    question_coverage: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    missing_question_aspects: List[str] = Field(default_factory=list)
    metrics_reliable: bool = False
    requires_external_legal_info: bool = False
    external_legal_note: Optional[str] = None
    claims: List[ClaimVerification] = Field(default_factory=list)
    removed_claims: List[str] = Field(default_factory=list)
    citations: List[Citation] = Field(default_factory=list)
    citation_completeness: float = Field(default=0.0, ge=0.0, le=1.0)
    citation_correctness: float = Field(default=0.0, ge=0.0, le=1.0)
    citation_precision: float = Field(default=0.0, ge=0.0, le=1.0)
