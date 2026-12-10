"""Pydantic schemas for deterministic NALSA / SLSA legal-aid eligibility checking."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class EligibilityOutcome(str, Enum):
    APPEARS_TO_MEET = "appears_to_meet_criteria"
    MORE_INFO_REQUIRED = "more_information_required"
    DOES_NOT_APPEAR_TO_MEET = "does_not_appear_to_meet_criteria"


class CourtForum(str, Enum):
    SUPREME_COURT = "supreme_court"
    HIGH_COURT_OR_DISTRICT = "high_court_or_district"


class LegalAidCheckRequest(BaseModel):
    state_or_ut: str = Field(..., min_length=2, max_length=100)
    court_forum: CourtForum = CourtForum.HIGH_COURT_OR_DISTRICT
    eligibility_category: str = Field(
        default="none",
        description="Section 12 category code (e.g., woman, child, sc_st, person_with_disability, industrial_workman, in_custody, trafficking_or_begar_victim, undeserved_want, none)",
    )
    annual_income_inr: Optional[int] = Field(default=None, ge=0)
    special_status: Optional[str] = Field(
        default=None,
        description="Optional state-specific status such as senior_citizen or transgender",
    )
    case_type: str = Field(default="civil_or_consumer", max_length=100)
    language: str = "en"


class LegalAidCheckResult(BaseModel):
    outcome: EligibilityOutcome
    authority_name: str
    applicable_rule: str
    satisfied_criteria: List[str] = Field(default_factory=list)
    missing_or_uncertain_criteria: List[str] = Field(default_factory=list)
    plain_language_explanation: str
    translated_explanation: Optional[str] = None
    required_documents: List[str] = Field(default_factory=list)
    official_sources: List[str] = Field(default_factory=list)
    helpline: str = "15100"
    disclaimer: str = (
        "Preliminary informational check only under Section 12 & 13(1) of the Legal Services "
        "Authorities Act, 1987. Official eligibility is decided solely by the concerned DLSA / SLSA / SCLSC."
    )
