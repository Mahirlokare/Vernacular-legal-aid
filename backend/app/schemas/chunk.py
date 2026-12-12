"""Pydantic schemas for structure-aware legal chunks and multilingual translation."""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.document import LegalSectionType


class ParagraphSpan(BaseModel):
    paragraph_id: str
    page_number: int
    text: str
    section_type: str = "unknown"


class ChunkMetadata(BaseModel):
    document_id: str
    chunk_id: str
    chunk_index: int
    page_numbers: List[int]
    primary_page: int
    paragraph_ids: List[str]
    primary_paragraph_id: str
    paragraph_spans: List[ParagraphSpan] = Field(default_factory=list)
    section_type: LegalSectionType
    section_heading: Optional[str] = None
    parent_section: Optional[str] = None
    document_type: str = "court_judgment"
    source_url: str = ""
    language: str = "en"
    legal_citations: List[str] = Field(default_factory=list)
    dates_mentioned: List[str] = Field(default_factory=list)
    case_references: List[str] = Field(default_factory=list)


class LegalChunk(BaseModel):
    chunk_id: str
    original_text: str
    metadata: ChunkMetadata


class LanguageInfo(BaseModel):
    code: str
    name: str
    native_name: str
    flores_code: str


class TranslationResult(BaseModel):
    original_text: str
    translated_text: str
    source_language: str
    target_language: str
    translation_engine: str
    is_fallback: bool = False
    warning: Optional[str] = None
    preserved_terms: List[str] = Field(default_factory=list)
    term_mappings: Dict[str, str] = Field(default_factory=dict)
