"""Pydantic schemas for legal deadline extraction and user-confirmed reminders."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class DateCategory(str, Enum):
    PAST_DATE = "past_date"
    FUTURE_HEARING_DATE = "future_hearing_date"
    EXPLICIT_DEADLINE = "explicit_deadline"
    EVENT_DEPENDENT_DEADLINE = "event_dependent_deadline"
    RULE_INFERRED_DEADLINE = "rule_inferred_deadline"
    INTEREST_CALCULATION_DATE = "interest_calculation_date"
    UNCERTAIN_DATE = "uncertain_date"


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
