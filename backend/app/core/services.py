
"""Shared backend service singletons with automatic external-source indexing."""

from __future__ import annotations

import importlib.util
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.ai_core.qa_engine import GroundedQAEngine
from app.config import Settings, get_settings
from app.core.privacy import is_expired, purge_document_completely
from app.core.storage import AppStorage
from app.ingestion.ocr import is_rapidocr_available, is_tesseract_available
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.qdrant_store import QdrantStore
from app.schemas.document import ParsedDocument


def get_provider_diagnostics(settings: Optional[Settings] = None) -> Dict[str, Any]:
    """Inspect active AI, retrieval, translation, and OCR capabilities without exposing secrets."""
    cfg = settings or get_settings()
    degraded: List[str] = []

    # Primary LLM provider and optional Groq fallback.
    llm_prov = cfg.llm_provider.strip().lower()

    if llm_prov == "gemini":
        primary_ready = bool(cfg.gemini_api_key.strip())
        fallback_ready = bool(cfg.groq_api_key.strip())
        primary_model = cfg.gemini_model

    elif llm_prov == "openai":
        primary_ready = bool(
            cfg.openai_api_key.strip() or cfg.openai_base_url.strip()
        )
        fallback_ready = bool(cfg.groq_api_key.strip())
        primary_model = cfg.openai_model

    elif llm_prov == "groq":
        primary_ready = bool(cfg.groq_api_key.strip())
        fallback_ready = False
        primary_model = cfg.groq_model

    else:
        primary_ready = False
        fallback_ready = False
        primary_model = "extractive_grounded"

    llm_ready = primary_ready or fallback_ready

    if not primary_ready and fallback_ready:
        degraded.append(
            f"Primary LLM provider '{llm_prov}' is not configured; "
            "Groq fallback is available."
        )
    elif not llm_ready:
        degraded.append(
            f"No credentials configured for LLM_PROVIDER={llm_prov}; "
            "using extractive fallback."
        )

    # Embedding provider.
    emb_prov = cfg.embedding_provider.strip().lower()
    st_installed = bool(importlib.util.find_spec("sentence_transformers"))

    if emb_prov == "sentence_transformers":
        emb_ready = st_installed
        if not st_installed:
            degraded.append(
                "EMBEDDING_PROVIDER=sentence_transformers but package is not installed."
            )
    else:
        emb_ready = False
        degraded.append(
            "Using local_lightweight hash embeddings; "
            "install requirements-ml.txt for multilingual-e5-base."
        )

    # Reranker.
    rerank_prov = cfg.reranker_provider.strip().lower()

    if rerank_prov == "cross_encoder":
        rerank_ready = st_installed
        if not st_installed:
            degraded.append(
                "RERANKER_PROVIDER=cross_encoder but sentence-transformers is not installed."
            )
    else:
        rerank_ready = False

    # Translation provider.
    trans_prov = cfg.translation_provider.strip().lower()
    transformers_installed = bool(
        importlib.util.find_spec("transformers")
        and importlib.util.find_spec("torch")
    )

    if trans_prov == "nllb_local":
        trans_ready = (
            transformers_installed
            and bool(importlib.util.find_spec("sentencepiece"))
        )
        if not trans_ready:
            degraded.append(
                "TRANSLATION_PROVIDER=nllb_local requires torch, "
                "transformers, and sentencepiece."
            )

    elif trans_prov == "indictrans2":
        trans_ready = transformers_installed
        if not transformers_installed:
            degraded.append(
                "TRANSLATION_PROVIDER=indictrans2 but torch/transformers are not installed."
            )

    elif trans_prov == "llm":
        trans_ready = llm_ready
        if not trans_ready:
            degraded.append(
                "TRANSLATION_PROVIDER=llm but no active LLM key is configured."
            )

    else:
        trans_ready = False
        degraded.append(
            "Using English-preserved fallback; configure nllb_local, "
            "LLM, or IndicTrans2 for regional translation."
        )

    # OCR availability.
    tesseract_ready = is_tesseract_available(cfg.tesseract_cmd)
    rapidocr_ready = is_rapidocr_available()
    ocr_ready = tesseract_ready or rapidocr_ready

    if not ocr_ready:
        degraded.append(
            "Neither Tesseract OCR nor RapidOCR is available; "
            "scanned image PDFs require OCR setup."
        )

    # Overall readiness.
    if llm_ready and emb_ready and trans_ready:
        readiness = "ready"
    elif emb_ready and rerank_ready and trans_ready and ocr_ready:
        readiness = "ready_local_neural"
    else:
        readiness = "degraded_offline"

    return {
        "readiness": readiness,
        "providers": {
            "llm": {
                "configured": llm_prov,
                "active": llm_ready,
                "model": primary_model,
                "primary_available": primary_ready,
                "fallback": (
                    "groq"
                    if fallback_ready and llm_prov != "groq"
                    else None
                ),
                "fallback_available": fallback_ready,
            },
            "embeddings": {
                "configured": emb_prov,
                "active": emb_ready,
                "model": (
                    cfg.embedding_model
                    if emb_ready
                    else "local_lightweight_768d"
                ),
            },
            "reranker": {
                "configured": rerank_prov,
                "active": rerank_ready,
                "model": (
                    cfg.reranker_model
                    if rerank_ready
                    else "heuristic"
                ),
            },
            "translation": {
                "configured": trans_prov,
                "active": trans_ready,
                "model": (
                    cfg.nllb_model
                    if trans_prov == "nllb_local"
                    else cfg.indictrans_en_indic_model
                    if trans_prov == "indictrans2"
                    else trans_prov
                ),
            },
            "ocr": {
                "available": ocr_ready,
                "engine": (
                    "tesseract"
                    if tesseract_ready
                    else "rapidocr"
                    if rapidocr_ready
                    else "none"
                ),
            },
        },
        "degraded_reasons": degraded,
    }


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
                    "section_heading": (
                        f"{item['act_name']} - {item['section_number']} "
                        f"({item['section_title']})"
                    ),
                    "section_type": "relevant_laws",
                    "original_text": (
                        f"{item['act_name']}, {item['section_number']} "
                        f"({item['section_title']}): {item['section_text']}"
                    ),
                    "document_type": "statute",
                    "source_url": item["source_url"],
                    "language": "en",
                    "legal_citations": [
                        f"{item['section_number']} of {item['act_name']}"
                    ],
                }
            )

    nalsa = ext_dir / "nalsa_eligibility_rules.json"
    if nalsa.exists():
        n_data = json.loads(nalsa.read_text(encoding="utf-8"))
        cats = "; ".join(
            f"{c['section']}: {c['label']}"
            for c in n_data.get("categorical_exemptions", [])
        )

        records.append(
            {
                "document_id": "nalsa_section12_summary",
                "chunk_id": "nalsa_section12_summary",
                "page_number": 1,
                "paragraph_id": "Section 12",
                "section_heading": (
                    "NALSA Free Legal Aid Eligibility (Section 12)"
                ),
                "section_type": "relevant_laws",
                "original_text": (
                    f"Under Section 12 of Legal Services Authorities Act, "
                    f"1987: {cats}. Helpline: 15100."
                ),
                "document_type": "legal_aid_guideline",
                "source_url": "https://nalsa.gov.in",
                "language": "en",
                "legal_citations": [
                    "Section 12 of Legal Services Authorities Act, 1987"
                ],
            }
        )

    if records:
        store.index_external_records(records)


def get_retriever() -> HybridRetriever:
    return HybridRetriever(store=get_qdrant_store())


def get_qa_engine() -> GroundedQAEngine:
    return GroundedQAEngine(retriever=get_retriever())


def load_owned_parsed_document(
    document_id: str,
    owner_id: str,
    storage: Optional[AppStorage] = None,
) -> ParsedDocument:
    from fastapi import HTTPException, status

    st = storage or get_storage()
    rec = st.get_document(document_id)

    if not rec:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    if rec["owner_id"] != owner_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this document.",
        )

    if is_expired(rec):
        purge_document_completely(document_id, owner_id, st, get_qdrant_store())
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This document has passed its retention period and was deleted.",
        )

    if rec["status"] != "ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Document is not ready "
                f"(current status: {rec['status']})."
            ),
        )

    json_path = Path(rec["extracted_json_path"])

    if not json_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Extracted document payload missing.",
        )

    return ParsedDocument.model_validate_json(
        json_path.read_text(encoding="utf-8")
    )
