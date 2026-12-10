"""Phase 5 tests for Qdrant indexing, hybrid retrieval, reranking, and owner isolation."""

from __future__ import annotations

import sys
from pathlib import Path

from qdrant_client import QdrantClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.ingestion.pdf_parser import parse_pdf_document  # noqa: E402
from app.processing.chunker import chunk_parsed_document  # noqa: E402
from app.retrieval.hybrid_retriever import HybridRetriever  # noqa: E402
from app.retrieval.qdrant_store import QdrantStore  # noqa: E402
from app.schemas.retrieval import RetrievalQuery  # noqa: E402
from scripts.index_external_sources import index_external_sources  # noqa: E402

RAW_DIR = PROJECT_ROOT / "data" / "raw"


def _build_memory_retriever() -> HybridRetriever:
    client = QdrantClient(":memory:")
    store = QdrantStore(client=client)
    index_external_sources(store=store)
    return HybridRetriever(store=store)


def test_hybrid_retrieval_reranking_and_external_separation() -> None:
    retriever = _build_memory_retriever()

    pdf_bytes = (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes()
    parsed = parse_pdf_document(pdf_bytes, "sample_consumer_judgment.pdf", "doc_ret_001")
    chunks = chunk_parsed_document(parsed, max_chunk_chars=500, overlap_paragraphs=0)
    indexed = retriever.store.index_user_chunks(chunks, owner_id="user_a")
    assert indexed == len(chunks)

    res = retriever.retrieve(
        RetrievalQuery(
            query="What compensation and refund did the court order under Section 35?",
            owner_id="user_a",
            document_ids=["doc_ret_001"],
            include_external_sources=True,
            top_k=4,
        )
    )

    assert res.has_sufficient_evidence is True
    assert len(res.user_passages) >= 1
    assert all(p.source_type == "user_document" for p in res.user_passages)
    assert any("42,500" in p.original_text for p in res.user_passages)
    assert res.comparison is not None
    assert len(res.external_passages) >= 1
    assert all(p.source_type == "external_legal_source" for p in res.external_passages)


def test_retrieval_owner_isolation_and_insufficient_evidence() -> None:
    retriever = _build_memory_retriever()

    pdf_bytes = (RAW_DIR / "sample_legal_notice.pdf").read_bytes()
    parsed = parse_pdf_document(pdf_bytes, "sample_legal_notice.pdf", "doc_priv_002")
    chunks = chunk_parsed_document(parsed)
    retriever.store.index_user_chunks(chunks, owner_id="owner_alpha")

    # Different user cannot retrieve owner_alpha's document
    other_res = retriever.retrieve(
        RetrievalQuery(
            query="security deposit Rs. 90,000",
            owner_id="owner_beta",
            document_ids=["doc_priv_002"],
            include_external_sources=False,
        )
    )
    assert other_res.user_passages == []
    assert other_res.has_sufficient_evidence is False

    # Unrelated question yields insufficient evidence
    unrelated_res = retriever.retrieve(
        RetrievalQuery(
            query="What is the orbital velocity of Jupiter moons?",
            owner_id="owner_alpha",
            document_ids=["doc_priv_002"],
            include_external_sources=False,
        )
    )
    assert unrelated_res.has_sufficient_evidence is False
    assert unrelated_res.user_passages == []
