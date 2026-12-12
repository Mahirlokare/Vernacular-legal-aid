"""Pydantic schemas for template-based first-level complaint draft generation."""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class OppositePartyEntry(BaseModel):
    name: str
    role: str = ""
    address: str = ""
    responsibility: str = ""


class FieldProvenance(BaseModel):
    field: str
    value: str
    page_number: int
    paragraph_id: str
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    verified: bool = False


class ExtractedComplaintFacts(BaseModel):
    document_id: str
    suggested_fields: Dict[str, str] = Field(default_factory=dict)
    missing_required_fields: List[str] = Field(default_factory=list)
    opposite_parties: List[OppositePartyEntry] = Field(default_factory=list)
    field_provenance: Dict[str, FieldProvenance] = Field(default_factory=dict)
    financial_breakdown: Dict[str, str] = Field(default_factory=dict)
    note: str = (
        "These values are unconfirmed suggestions extracted from the document. "
        "Review, edit, and explicitly confirm all facts before generating a draft."
    )


class ComplaintGenerateRequest(BaseModel):
    template_id: str = "consumer_dispute_cpa2019_s35"
    document_id: Optional[str] = None
    confirmed_by_user: bool = False
    confirmed_fields: Dict[str, str] = Field(default_factory=dict)
    opposite_parties: List[OppositePartyEntry] = Field(default_factory=list)


class ComplaintDraft(BaseModel):
    draft_id: str
    owner_id: str
    template_id: str
    document_id: Optional[str] = None
    title: str
    draft_text: str
    confirmed_fields: Dict[str, str] = Field(default_factory=dict)
    opposite_parties: List[OppositePartyEntry] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    unverified_assumptions: List[str] = Field(default_factory=list)
    is_preliminary: bool = True
    legally_reviewed: bool = False
    filed: bool = False
    official_portal: str = "https://e-jagriti.gov.in"
    ejagriti_bundle_checklist: List[str] = Field(default_factory=list)
    updated_at: str


class ComplaintUpdateRequest(BaseModel):
    draft_text: str = Field(..., min_length=20)
    confirmed_fields: Optional[Dict[str, str]] = None
