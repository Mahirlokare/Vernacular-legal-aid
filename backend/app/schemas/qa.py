"""Pydantic schemas for structured summarization and multilingual grounded Q&A."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field

from app.schemas.citation import Citation, GroundingReport


class DisclaimerBlock(BaseModel):
    items: List[str] = Field(
        default_factory=lambda: [
            "This tool provides general informational assistance based on the uploaded document.",
            "AI-generated simplifications and translations may contain errors.",
            "This tool is not a substitute for a qualified lawyer or legal advice.",
            "All legal deadlines and procedural requirements must be independently verified.",
            "Seek qualified professional assistance for urgent or high-stakes legal matters.",
        ]
    )
    referral_name: str = "National Legal Services Authority (NALSA) / District Legal Services Authority (DLSA)"
    referral_helpline: str = "15100"
    referral_url: str = "https://nalsa.gov.in"


class SummarySection(BaseModel):
    key: str
    title: str
    content: str
    translated_content: Optional[str] = None
    citations: List[Citation] = Field(default_factory=list)


class StructuredSummary(BaseModel):
    document_id: str
    language: str = "en"
    sections: List[SummarySection] = Field(default_factory=list)
    uncertainties_and_missing_info: List[str] = Field(default_factory=list)
    disclaimer: DisclaimerBlock = Field(default_factory=DisclaimerBlock)


class QARequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    document_id: Optional[str] = None
    language: str = "en"
    include_external_sources: bool = True


class EvidenceBreakdown(BaseModel):
    explicit_document_facts: List[str] = Field(default_factory=list)
    verified_external_sources: List[str] = Field(default_factory=list)
    inferred_or_uncertain: List[str] = Field(default_factory=list)
    cannot_be_determined: List[str] = Field(default_factory=list)


class QAResponse(BaseModel):
    question: str
    document_id: Optional[str] = None
    language: str
    answer: str
    original_english_answer: str
    needs_document_upload: bool = False
    insufficient_evidence: bool = False
    evidence_breakdown: EvidenceBreakdown = Field(default_factory=EvidenceBreakdown)
    citations: List[Citation] = Field(default_factory=list)
    grounding: Optional[GroundingReport] = None
    possible_next_steps: List[str] = Field(default_factory=list)
    disclaimer: DisclaimerBlock = Field(default_factory=DisclaimerBlock)
    translation_engine: str = "identity"
