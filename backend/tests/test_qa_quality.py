"""General-purpose QA quality regressions using fictional source passages."""

import pytest

from app.ai_core.citation_grounder import verify_and_ground_answer
from app.ai_core.question_parts import assess_parts, question_parts
from app.ai_core.qa_engine import GroundedQAEngine, _extractive_candidate_answer
from app.retrieval.hybrid_retriever import HybridRetriever, detect_query_intents
from app.schemas.qa import QARequest
from app.schemas.retrieval import RetrievalResult, RetrievedPassage


def passage(text, n=1, section="unknown"):
    return RetrievedPassage(chunk_id=f"c{n}", document_id="fiction", page_number=n,
                            paragraph_id=f"p{n}", section_type=section, original_text=text)


def test_multiple_questions_reserve_evidence_across_pages():
    q = "What filing fee was paid? When was the notice delivered?"
    corpus = [
        passage("The registry recorded the filing fee of Rs. 400.", 1),
        passage("The building has a public entrance.", 2),
        passage("The notice was delivered on 4 June 2025.", 3),
    ]
    selected = HybridRetriever._augment_with_section_passages(
        q, [corpus[1]], corpus, detect_query_intents(q), 1,
    )
    assert {p.paragraph_id for p in selected} >= {"p1", "p3"}
    assert len(question_parts(q)) == 2


def test_partial_coverage_is_separate_from_citation_support():
    q = "What filing fee was paid? When was the notice delivered?"
    score, missing = assess_parts(q, "The filing fee was Rs. 400.")
    assert score == 0.5
    assert missing == ["When was the notice delivered"]
    report = verify_and_ground_answer("The filing fee was Rs. 400.",
                                      [passage("The filing fee was Rs. 400.")], question=q)
    assert report.answer_status == "partial"
    assert report.question_coverage == 0.5
    assert report.citation_completeness == 1
    assert assess_parts("Explain the decision", "The decision was issued.") == (None, [])


def test_allegation_and_requested_relief_are_not_findings_or_orders():
    source = passage("The claimant alleged the service failed and requested a refund.",
                     section="relief_claimed")
    result = verify_and_ground_answer("The court ordered a refund.", [source])
    assert result.insufficient_evidence
    assert not result.citations
    result = verify_and_ground_answer("The claimant alleged the service failed.", [source])
    assert result.is_grounded


def test_provision_mentions_do_not_support_interpretation_or_another_act():
    source = passage("The notice refers to Section 14 of the Example Property Act.")
    assert verify_and_ground_answer(
        "Section 14 of the Example Property Act permits eviction.", [source]
    ).insufficient_evidence
    assert verify_and_ground_answer(
        "The notice refers to Section 14 of the Example Finance Act.", [source]
    ).insufficient_evidence


def test_no_cross_sentence_number_matching_and_correct_page():
    sources = [passage("The filing fee was Rs. 400. The deposit was Rs. 900.", 4)]
    assert verify_and_ground_answer("The filing fee was Rs. 900.", sources).insufficient_evidence
    result = verify_and_ground_answer("The deposit was Rs. 900.", sources)
    assert result.citations[0].paragraph_id == "p4"
    assert result.citations[0].page_number == 4


def test_final_order_not_truncated_by_other_section_additions():
    order = [passage(f"{n}. The authority directs the respondent to file record {n}.",
                     n, "final_order") for n in range(1, 15)]
    others = [passage(f"Evidence record {n}.", n, "evidence") for n in range(15, 25)]
    selected = HybridRetriever._augment_with_section_passages(
        "List all directions", others, others + order, detect_query_intents("List all directions"), 1,
    )
    assert {p.chunk_id for p in order} <= {p.chunk_id for p in selected}


def test_local_fallback_answers_supported_parts_without_inventing():
    sources = [passage("The filing fee was Rs. 400.", 1),
               passage("The notice was delivered on 4 June 2025.", 2)]
    answer = _extractive_candidate_answer(
        "What filing fee was paid? When was the notice delivered?", sources,
    )
    assert "400" in answer and "4 June 2025" in answer


def test_markdown_layout_survives_grounding():
    source = passage("The filing fee was Rs. 400. The deposit was Rs. 900.")
    answer = "## Records\n\n- **Filing fee:** The filing fee was Rs. 400.\n- The deposit was Rs. 900."
    result = verify_and_ground_answer(answer, [source])
    assert result.verified_answer == answer


@pytest.mark.parametrize("response", [None, '{"answer":', "The filing fee was Rs. 999."])
def test_provider_failure_uses_local_grounded_fallback(response):
    class Retriever:
        def retrieve(self, query):
            return RetrievalResult(query=query.query, has_sufficient_evidence=True,
                                   user_passages=[passage("The filing fee was Rs. 400.")])

    class TimedOutProvider:
        def invoke_prompt_safe(self, *args, **kwargs):
            return response, "fallback", "Provider timed out" if response is None else None

    engine = GroundedQAEngine(retriever=Retriever(), llm_client=TimedOutProvider())
    result = engine.answer_question(QARequest(question="What was the filing fee?",
                                               document_id="fiction", include_external_sources=False),
                                    owner_id="test")
    assert "400" in result.answer
    assert result.citations[0].paragraph_id == "p1"
