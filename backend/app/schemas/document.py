"""Pydantic schemas for document ingestion, OCR, and legal-structure detection."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class ExtractionMethod(str, Enum):
    PYMUPDF = "pymupdf"
    TESSERACT_OCR = "tesseract_ocr"
    RAPIDOCR = "rapidocr"
    CUSTOM_OCR = "custom_ocr"
    BROWSER_PDFJS = "browser_pdfjs"


class LegalDocumentType(str, Enum):
    CONSUMER_ORDER = "consumer_order"
    COURT_JUDGMENT = "court_judgment"
    LEGAL_NOTICE = "legal_notice"
    FIR_REPORT = "fir_report"
    RENTAL_AGREEMENT = "rental_agreement"
    HEADINGLESS_ORDER = "headingless_order"
    GENERAL_LEGAL = "general_legal"


class LegalSectionType(str, Enum):
    CASE_DETAILS = "case_details"
    FACTS = "facts"
    ISSUES = "issues"
    RELIEF_CLAIMED = "relief_claimed"
    ARGUMENTS = "arguments"
    EVIDENCE = "evidence"
    FINDINGS = "findings"
    RELEVANT_LAWS = "relevant_laws"
    COURT_REASONING = "court_reasoning"
    FINAL_ORDER = "final_order"
    IMPORTANT_DATES = "important_dates"
    OTHER = "other"
    UNKNOWN = "unknown"


class ProcessingStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float


class ExtractedParagraph(BaseModel):
    document_id: str
    page_number: int = Field(..., ge=1)
    paragraph_id: str
    order_index: int = Field(..., ge=0)
    original_text: str
    bbox: Optional[BoundingBox] = None
    extraction_method: ExtractionMethod
    ocr_confidence: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    section_type: LegalSectionType = LegalSectionType.UNKNOWN
    section_heading: Optional[str] = None


class DetectedSection(BaseModel):
    section_type: LegalSectionType
    heading: Optional[str] = None
    start_page: int
    end_page: int
    paragraph_ids: List[str]
    confidence: float = Field(..., ge=0.0, le=1.0)


class ExtractionError(BaseModel):
    page_number: Optional[int] = None
    stage: str
    message: str


class DocumentMetadata(BaseModel):
    document_id: str
    owner_id: str
    filename: str
    file_size_bytes: int
    page_count: int
    raw_file_path: str
    extracted_json_path: str
    status: ProcessingStatus
    ocr_pages: List[int] = Field(default_factory=list)
    detected_language: str = "en"
    created_at: str


class ParsedDocument(BaseModel):
    document_id: str
    filename: str
    page_count: int
    has_usable_text: bool
    document_type: LegalDocumentType = LegalDocumentType.GENERAL_LEGAL
    text_pages: List[int] = Field(default_factory=list)
    ocr_pages: List[int] = Field(default_factory=list)
    failed_pages: List[int] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    detected_language: str = "en"
    paragraphs: List[ExtractedParagraph] = Field(default_factory=list)
    sections: List[DetectedSection] = Field(default_factory=list)
    errors: List[ExtractionError] = Field(default_factory=list)
