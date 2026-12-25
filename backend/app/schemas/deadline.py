"""Pydantic schemas for legal deadline extraction and user-confirmed reminders."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class DateCategory(str, Enum):
    PAST_DATE = "past_date"
    FUTURE_HEARING_DATE = "future_hearing_date"
    EXPLICIT_DEADLINE = "explicit_deadline"
    RELATIVE_DEADLINE = "relative_deadline"
    EVENT_DEPENDENT_DEADLINE = "event_dependent_deadline"
    RULE_INFERRED_DEADLINE = "rule_inferred_deadline"
    INTEREST_CALCULATION_DATE = "interest_calculation_date"
    UNCERTAIN_DATE = "uncertain_date"


class DateEvidence(BaseModel):
    page_number: int
    paragraph_id: str
    text: str


class ExtractedDateItem(BaseModel):
    date_id: str
    document_id: str
    original_expression: str
    normalized_date: Optional[str] = None
    category: DateCategory
    associated_event: str
    surrounding_sentence: str
    page_number: int
    paragraph_id: str
    reason: str
    trigger_event: Optional[str] = None
    requires_external_verification: bool = False
    external_rule_reference: Optional[str] = None
    duration: Optional[str] = None
    reference_date: Optional[str] = None
    responsible_party: Optional[str] = None
    action: Optional[str] = None
    interest_rate: Optional[str] = None
    principal: Optional[str] = None
    interest_end: Optional[str] = None
    related_expressions: List[str] = Field(default_factory=list)
    evidence: List[DateEvidence] = Field(default_factory=list)


class DeadlineExtractionResult(BaseModel):
    document_id: str
    reference_date: str
    items: List[ExtractedDateItem] = Field(default_factory=list)
    note: str = (
        "Extracted dates are informational only. Always verify compliance deadlines "
        "and statutory limitation rules with the court record or a qualified lawyer."
    )


class ReminderConfirmRequest(BaseModel):
    document_id: str
    date_id: Optional[str] = None
    title: str = Field(..., min_length=3, max_length=200)
    reminder_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: str = ""
    confirmed: bool = False


class ReminderItem(BaseModel):
    reminder_id: str
    owner_id: str
    document_id: str
    date_id: Optional[str] = None
    title: str
    reminder_date: str
    notes: str = ""
    confirmed_at: str
