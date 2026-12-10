"""Shared backend service singletons with automatic external-source indexing."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from app.ai_core.qa_engine import GroundedQAEngine
from app.config import get_settings
from app.core.storage import AppStorage
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.qdrant_store import QdrantStore
from app.schemas.document import ParsedDocument


@lru_cache
def get_storage() -> AppStorage:
    return AppStorage()


@lru_cache
def get_qdrant_store() -> QdrantStore:
    store = QdrantStore()
    if not store.fetch_external_passages():
        _seed_external_sources(store)
    return store


def _seed_external_sources(store: QdrantStore) -> None:
    ext_dir = get_settings().external_sources_dir
    records = []
    india_code = ext_dir / "india_code_provisions.json"
    if india_code.exists():
        for item in json.loads(india_code.read_text(encoding="utf-8")):
            records.append(
                {
                    "document_id": item["provision_id"],
                    "chunk_id": item["provision_id"],
                    "page_number": 1,
                    "paragraph_id": item["section_number"],
                    "section_heading": f"{item['act_name']} - {item['section_number']} ({item['section_title']})",
                    "section_type": "relevant_laws",
                    "original_text": f"{item['act_name']}, {item['section_number']} ({item['section_title']}): {item['section_text']}",
                    "document_type": "statute",
                    "source_url": item["source_url"],
                    "language": "en",
                    "legal_citations": [f"{item['section_number']} of {item['act_name']}"],
                }
            )
    nalsa = ext_dir / "nalsa_eligibility_rules.json"
    if nalsa.exists():
        n_data = json.loads(nalsa.read_text(encoding="utf-8"))
        cats = "; ".join(f"{c['section']}: {c['label']}" for c in n_data.get("categorical_exemptions", []))
        records.append(
            {
                "document_id": "nalsa_section12_summary",
                "chunk_id": "nalsa_section12_summary",
                "page_number": 1,
                "paragraph_id": "Section 12",
                "section_heading": "NALSA Free Legal Aid Eligibility (Section 12)",
                "section_type": "relevant_laws",
                "original_text": f"Under Section 12 of Legal Services Authorities Act, 1987: {cats}. Helpline: 15100.",
                "document_type": "legal_aid_guideline",
                "source_url": "https://nalsa.gov.in",
                "language": "en",
                "legal_citations": ["Section 12 of Legal Services Authorities Act, 1987"],
            }
        )
    if records:
        store.index_external_records(records)


def get_retriever() -> HybridRetriever:
    return HybridRetriever(store=get_qdrant_store())


def get_qa_engine() -> GroundedQAEngine:
    return GroundedQAEngine(retriever=get_retriever())


def load_owned_parsed_document(document_id: str, owner_id: str, storage: Optional[AppStorage] = None) -> ParsedDocument:
    from fastapi import HTTPException, status

    st = storage or get_storage()
    rec = st.get_document(document_id)
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if rec["owner_id"] != owner_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this document.")
    if rec["status"] != "ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document is not ready (current status: {rec['status']}).",
        )
    json_path = Path(rec["extracted_json_path"])
    if not json_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Extracted document payload missing.")
    return ParsedDocument.model_validate_json(json_path.read_text(encoding="utf-8"))
