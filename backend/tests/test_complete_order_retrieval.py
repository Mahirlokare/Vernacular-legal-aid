"""Regression coverage for complete-order retrieval and extractive answers."""

from app.ai_core.qa_engine import _extractive_candidate_answer
from app.ai_core.citation_grounder import _expand_to_paragraph_candidates
from app.retrieval.hybrid_retriever import HybridRetriever, detect_query_intents
from app.schemas.retrieval import RetrievedPassage


def test_complete_order_keeps_directions_beyond_normal_limits() -> None:
    query = "List all directions in the final order"
    orders = [
        RetrievedPassage(
            chunk_id=f"c{i}",
            document_id="fictional",
            page_number=i,
            paragraph_id=f"p_{i}_001",
            section_type="final_order",
            original_text=f"{i}. Party {i} must pay Rs. {i * 100} in costs.",
        )
        for i in range(1, 19)
    ]
    facts = RetrievedPassage(
        chunk_id="facts",
        document_id="fictional",
        page_number=1,
        paragraph_id="p_1_002",
        section_type="facts",
        original_text="The application was filed in May.",
    )
    selected = HybridRetriever._augment_with_section_passages(
        query, [facts], [facts, *orders], detect_query_intents(query), top_k=5
    )
    assert {p.chunk_id for p in selected if p.section_type == "final_order"} == {
        p.chunk_id for p in orders
    }
    answer = _extractive_candidate_answer(query, selected)
    for i in range(1, 19):
        assert f"Party {i} must pay Rs. {i * 100} in costs." in answer


def test_focused_query_keeps_normal_result_limit() -> None:
    passages = [
        RetrievedPassage(
            chunk_id=f"c{i}", document_id="fictional", page_number=i,
            paragraph_id=f"p_{i}", section_type="facts", original_text=f"Fact {i}."
        )
        for i in range(1, 15)
    ]
    selected = HybridRetriever._augment_with_section_passages(
        "What happened?", passages, passages, detect_query_intents("What happened?"), top_k=3
    )
    assert len(selected) == 8


def test_split_paragraph_fragments_are_not_discarded() -> None:
    first = RetrievedPassage(
        chunk_id="a", document_id="fictional", page_number=1,
        paragraph_id="p_1_001", section_type="final_order",
        original_text="Alpha must pay the first amount.",
    )
    second = first.model_copy(update={
        "chunk_id": "b", "original_text": "Beta must pay the second amount."
    })
    expanded = _expand_to_paragraph_candidates([first, second, first])
    assert [p.original_text for p in expanded] == [first.original_text, second.original_text]


def test_complete_order_survives_pdf_index_and_grounding() -> None:
    import pymupdf
    from qdrant_client import QdrantClient

    from app.ai_core.qa_engine import GroundedQAEngine
    from app.ingestion.pdf_parser import parse_pdf_document
    from app.processing.chunker import chunk_parsed_document
    from app.retrieval.qdrant_store import QdrantStore
    from app.schemas.qa import QARequest

    class OfflineLLM:
        def invoke_prompt_safe(self, *args, **kwargs):
            return "", "extractive_grounded", None

    names = [
        "Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot",
        "Golf", "Hotel", "India", "Juliet", "Kilo", "Lima",
        "Mike", "November", "Oscar", "Papa", "Quebec", "Romeo",
    ]
    with pymupdf.open() as pdf:
        for start in range(0, len(names), 6):
            page = pdf.new_page()
            lines = ["FINAL ORDER"] if start == 0 else []
            lines.extend(
                f"{i + 1}. {names[i]} must pay Rs. {1000 + i} in costs."
                for i in range(start, start + 6)
            )
            for line_index, line in enumerate(lines):
                page.insert_text((60, 65 + line_index * 28), line)
        parsed = parse_pdf_document(pdf.tobytes(), "fictional.pdf", "fictional")

    client = QdrantClient(":memory:")
    try:
        store = QdrantStore(client=client)
        store.index_user_chunks(chunk_parsed_document(parsed, max_chunk_chars=300), owner_id="test")
        engine = GroundedQAEngine(retriever=HybridRetriever(store=store), llm_client=OfflineLLM())
        response = engine.answer_question(
            QARequest(question="List all directions in the final order", document_id="fictional", language="en"),
            owner_id="test",
        )
        for i, name in enumerate(names):
            assert f"{name} must pay Rs. {1000 + i} in costs." in response.original_english_answer
        assert response.citations
    finally:
        client.close()
