"""Pydantic schemas for hybrid retrieval and reranking."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class RetrievedPassage(BaseModel):
    chunk_id: str
    document_id: str
    page_number: int
    paragraph_id: str
    paragraph_spans: List[Dict[str, Any]] = Field(default_factory=list)
    section_heading: Optional[str] = None
    section_type: str = "unknown"
    original_text: str
    document_type: str = "court_judgment"
    source_url: str = ""
    language: str = "en"
    source_type: str = "user_document"  # "user_document" | "external_legal_source"
    semantic_score: float = 0.0
    keyword_score: float = 0.0
    legal_ref_score: float = 0.0
    fused_score: float = 0.0
    rerank_score: float = 0.0


class RerankComparison(BaseModel):
    query: str
    before_rerank_ids: List[str]
    after_rerank_ids: List[str]
    order_changed: bool


class RetrievalQuery(BaseModel):
    query: str
    owner_id: str
    document_ids: List[str] = Field(default_factory=list)
    section_types: List[str] = Field(default_factory=list)
    include_external_sources: bool = True
    top_k: int = 5


class RetrievalResult(BaseModel):
    query: str
    user_passages: List[RetrievedPassage] = Field(default_factory=list)
    external_passages: List[RetrievedPassage] = Field(default_factory=list)
    has_sufficient_evidence: bool = True
    comparison: Optional[RerankComparison] = None
