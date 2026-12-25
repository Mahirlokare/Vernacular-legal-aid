"""Regression tests for legal-fact preservation, translation safety and retention."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.ai_core import summarizer as S
from app.ai_core.citation_grounder import _numbers, _score_passage_support
from app.ai_core.llm_client import sanitize_untrusted_text
from app.core.storage import AppStorage
from app.processing.translator import LLMTranslator
from app.schemas.document import ExtractedParagraph, ExtractionMethod, LegalSectionType
from app.schemas.retrieval import RetrievedPassage
from app.tools.deadline_extractor import _RELATIVE_PERIOD_RE


def _passage(text):
    return RetrievedPassage(chunk_id="c", document_id="d", page_number=1, paragraph_id="p1",
                            original_text=text, source_type="user_document")


def test_indian_digit_grouping_is_one_number():
    assert _numbers("Rs. 1,50,000") == {"150000"}


@pytest.mark.parametrize("claim,source", [
    ("Beta Finance shall pay Rs. 5,000 to the complainant.",
     "Alpha Motors shall pay Rs. 5,000 to the complainant. Beta Finance shall pay Rs. 9,000."),
    ("The insurer is liable for the repair cost of the vehicle.",
     "The insurer is not liable for the repair cost of the vehicle."),
    ("The amount of Rs. 500 is payable within 30 days of 2 May 2025 order.",
     "The amount of Rs. 500 is payable within 45 days of 2 May 2025 order."),
])
def test_altered_claim_is_not_supported(claim, source):
    assert _score_passage_support(claim, _passage(source))[1] is False


def test_fenced_review_json_is_parsed():
    paragraph = ExtractedParagraph(document_id="d", page_number=1, paragraph_id="p1", order_index=0,
                                   original_text="x", extraction_method=ExtractionMethod.PYMUPDF,
                                   section_type=LegalSectionType.FACTS)
    fenced = "```json\n" + json.dumps({"findings": []}) + "\n```"
    assert S._parse_summary_review_response(fenced, [paragraph]) == []


def test_lossy_review_rewrite_is_ignored():
    summary = "The dealer Alpha sold a scooter to Ravi Kumar for Rs. 80,000 on 2 March 2025."
    finding = {"type": "clarity", "current_text": summary, "proposed_text": "The dealer sold a scooter."}
    assert S._apply_summary_review_findings(summary, [finding], "facts") == summary


@pytest.mark.parametrize("order,expected", [
    ("The appeal is dismissed.", "The appeal was dismissed."),
    ("The prayer for costs is disallowed and the petition is dismissed.", "The petition was dismissed."),
])
def test_practical_meaning_states_the_real_outcome(order, expected):
    section = S.SummarySection(key="final_order", title="t", content=order, citations=[])
    text = S._build_practical_meaning_text(section, None, [], order)
    assert expected in text
    assert "was allowed" not in text


@pytest.mark.parametrize("phrase", [
    "within a period of 30 days", "within 45 (forty-five) days",
    "within a period of four weeks", "within fourteen days",
])
def test_common_deadline_phrasings_are_found(phrase):
    assert _RELATIVE_PERIOD_RE.search(phrase)


def test_translation_that_loses_amounts_is_rejected():
    class FakeLLM:
        def invoke_prompt_safe(self, *args, **kwargs):
            return "आपको भुगतान करना होगा", "gemini", None

    result = LLMTranslator(FakeLLM()).translate("You must pay Rs. 5,000 within 45 days.", "en", "hi")
    assert result.is_fallback
    assert "5,000" in result.translated_text


def test_legal_demand_wording_is_not_treated_as_prompt_injection():
    text = "You are now called upon to pay Rs. 10,000."
    assert sanitize_untrusted_text(text) == text


def test_expired_complaint_drafts_are_purged(tmp_path):
    storage = AppStorage(tmp_path / "t.db")
    old = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    with storage._connect() as conn:
        conn.execute("INSERT INTO complaint_drafts VALUES ('a','o',NULL,'t','t','{}',?)", (old,))
    assert storage.purge_expired_drafts(24) == 1
