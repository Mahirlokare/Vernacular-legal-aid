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
from app.schemas.retrieval import RetrievalQuery, RetrievedPassage  # noqa: E402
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


def test_unicode_bm25_pagination_and_dimension_mismatch() -> None:
    import pytest
    from app.retrieval.embeddings import LocalLightweightEmbeddingProvider
    from app.schemas.chunk import ChunkMetadata, LegalChunk, ParagraphSpan
    from app.schemas.document import LegalSectionType

    client = QdrantClient(":memory:")
    store = QdrantStore(client=client)

    # Index 280 chunks (> batch_size 250) to verify full scroll pagination
    batch_chunks = []
    for i in range(280):
        cid = f"chk_pg_{i:03d}"
        pid = f"p_1_{i:03d}"
        txt = f"शिकायतकर्ता को परतावा और मुआवजा संख्या {i} दिया जाना चाहिए।" if i == 275 else f"Routine clause number {i} in record."
        batch_chunks.append(
            LegalChunk(
                chunk_id=cid,
                original_text=txt,
                metadata=ChunkMetadata(
                    document_id="doc_many",
                    chunk_id=cid,
                    chunk_index=i,
                    page_numbers=[1],
                    primary_page=1,
                    paragraph_ids=[pid],
                    primary_paragraph_id=pid,
                    paragraph_spans=[ParagraphSpan(paragraph_id=pid, page_number=1, text=txt, section_type="facts")],
                    section_type=LegalSectionType.FACTS,
                ),
            )
        )
    store.index_user_chunks(batch_chunks, owner_id="usr_pag")
    fetched = store.fetch_user_passages(owner_id="usr_pag", document_ids=["doc_many"])
    assert len(fetched) == 280
    target = next(p for p in fetched if p.paragraph_id == "p_1_275")
    assert len(target.paragraph_spans) == 1

    # Unicode Devanagari query ranks the Hindi/Marathi chunk cleanly via BM25
    retriever = HybridRetriever(store=store)
    bm25_scores = retriever._bm25_rank("परतावा मुआवजा", fetched)
    assert bm25_scores["chk_pg_275"] > 0.5

    # Simulate mismatched embedding dimension against the same Qdrant client
    class Fake1024Embedder(LocalLightweightEmbeddingProvider):
        dimension = 1024
        provider_name = "fake_1024d"

    with pytest.raises(RuntimeError, match="dimension"):
        QdrantStore(client=client, embedding_provider=Fake1024Embedder())


def test_reranker_prefers_final_order_over_relief_claimed() -> None:
    from app.retrieval.reranker import HeuristicCrossReranker

    reranker = HeuristicCrossReranker()
    claim_p = RetrievedPassage(
        chunk_id="c_claim",
        document_id="doc_x",
        page_number=1,
        paragraph_id="p_1_003",
        section_type="relief_claimed",
        original_text="The Complainant claimed refund of Rs. 5,00,000/- and compensation Rs. 1,00,000/-.",
        fused_score=0.05,
    )
    order_p = RetrievedPassage(
        chunk_id="c_order",
        document_id="doc_x",
        page_number=2,
        paragraph_id="p_2_004",
        section_type="final_order",
        original_text="The Opposite Party is directed to refund Rs. 40,000/- and pay Rs. 5,000/- compensation.",
        fused_score=0.04,
    )
    ranked = reranker.rerank("What refund and compensation did the court order?", [claim_p, order_p], top_k=2)
    assert ranked[0].chunk_id == "c_order"
