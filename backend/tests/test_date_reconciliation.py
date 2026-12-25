"""Synthetic, source-linked date classification regressions."""

from datetime import date
from pathlib import Path

import pytest

from app.ai_core.summarizer import summarize_parsed_document
from app.schemas.deadline import DateCategory as C
from app.schemas.document import ExtractedParagraph, ExtractionMethod, LegalSectionType as S, ParsedDocument
from app.tools.deadline_extractor import extract_deadlines_from_document, normalize_date_string


def document(*texts, section=S.UNKNOWN):
    paragraphs = [
        ExtractedParagraph(document_id="fiction", page_number=i + 1, paragraph_id=f"p{i + 1}",
                           order_index=i, original_text=text, extraction_method=ExtractionMethod.PYMUPDF,
                           section_type=section)
        for i, text in enumerate(texts)
    ]
    return ParsedDocument(document_id="fiction", filename="fiction.pdf", page_count=len(paragraphs),
                          has_usable_text=True, paragraphs=paragraphs)


def dates(*texts, section=S.UNKNOWN):
    return extract_deadlines_from_document(document(*texts, section=section), date(2026, 12, 1)).items


def test_historical_interest_hearing_and_compliance_are_separate():
    items = dates(
        "The appliance was purchased on 10 March 2026.",
        "The compressor failed on 30 March 2026.",
        "Complaints were filed on 2 April 2026 and 18 April 2026.",
        "The order dated 15 November 2026 directs payment on or before 15 December 2026.",
        "Interest at 9% on Rs. 5000 runs from 2 April 2026 until payment.",
        "The next hearing is on 12 January 2027.",
    )
    by_date = {}
    for item in items:
        by_date.setdefault(item.normalized_date, set()).add(item.category)
    assert C.PAST_DATE in by_date["2026-03-10"]
    assert by_date["2026-03-30"] == {C.PAST_DATE}
    assert by_date["2026-04-02"] == {C.PAST_DATE, C.INTEREST_CALCULATION_DATE}
    assert C.PAST_DATE in by_date["2026-04-18"]
    assert C.EXPLICIT_DEADLINE in by_date["2026-12-15"]
    assert by_date["2027-01-12"] == {C.FUTURE_HEARING_DATE}
    interest = next(i for i in items if i.category == C.INTEREST_CALCULATION_DATE)
    assert interest.interest_rate == "9%" and interest.principal == "Rs. 5000"


def test_equivalent_period_is_one_deadline_with_all_sources():
    items = dates(
        "This order dated 15 November 2026.",
        "The respondent must pay on or before 15 December 2026.",
        "The respondent must pay within 30 days from the date of the order.",
    )
    deadlines = [i for i in items if i.category in (C.EXPLICIT_DEADLINE, C.RELATIVE_DEADLINE)]
    assert len(deadlines) == 1
    d = deadlines[0]
    assert d.normalized_date == "2026-12-15" and d.duration == "within 30 days"
    assert d.reference_date == "2026-11-15"
    assert {e.paragraph_id for e in d.evidence} == {"p1", "p2", "p3"}


def test_distinct_obligations_do_not_merge_by_date_or_duration():
    items = dates(
        "Alpha must pay Rs. 100 by 15 December 2026.",
        "Beta must pay Rs. 200 by 15 December 2026.",
        "Alpha must file the report within 15 days of receipt of the notice.",
        "Alpha must submit the appeal within 15 days of service of the order.",
    )
    assert len([i for i in items if i.category == C.EXPLICIT_DEADLINE]) == 2
    assert len([i for i in items if i.category == C.EVENT_DEPENDENT_DEADLINE]) == 2


def test_received_trigger_requires_matching_party_and_object():
    items = dates(
        "The respondent received the notice on 1 November 2026.",
        "The respondent must file within 15 days of receipt of the notice.",
        "The applicant must file within 15 days of receipt of the notice.",
    )
    computed = next(i for i in items if i.category == C.RELATIVE_DEADLINE)
    assert computed.normalized_date == "2026-11-16"
    assert {e.paragraph_id for e in computed.evidence} == {"p1", "p2"}
    pending = next(i for i in items if i.category == C.EVENT_DEPENDENT_DEADLINE)
    assert pending.normalized_date is None and pending.requires_external_verification


def test_historical_period_and_claim_are_not_binding():
    items = dates("The machine failed within 30 days of delivery.",
                  "The claimant requested payment within 15 days of receipt.", section=S.RELIEF_CLAIMED)
    assert not any(i.category in (C.EXPLICIT_DEADLINE, C.RELATIVE_DEADLINE, C.EVENT_DEPENDENT_DEADLINE)
                   for i in items)


def test_repeated_obligation_keeps_evidence_and_expired_deadline_stays_deadline():
    items = dates("Alpha must file by 1 November 2026.", "Alpha must file by 1 November 2026.")
    assert len(items) == 1 and items[0].category == C.EXPLICIT_DEADLINE
    assert items[0].requires_external_verification
    assert len(items[0].evidence) == 2


def test_ambiguous_and_invalid_dates_are_not_calculated():
    assert normalize_date_string("03/04/2026") is None
    assert normalize_date_string("31.02.2026") is None
    assert normalize_date_string("2026-12-15") == "2026-12-15"
    items = dates("The respondent must pay by 03/04/2026.",
                  "The respondent must file within 1 month from 31 January 2026.")
    assert any(i.category == C.UNCERTAIN_DATE for i in items)
    assert all(i.normalized_date is None for i in items)


def test_summary_uses_same_categories_and_sources_without_headings():
    doc = document("The incident occurred on 2 March 2026.",
                   "The respondent must pay by 15 December 2026.",
                   "The next hearing is on 12 January 2027.")
    summary = summarize_parsed_document(doc)
    section = next(s for s in summary.sections if s.key == "important_dates")
    assert "Historical dates" in section.content
    assert "Scheduled proceedings" in section.content
    assert "Explicit deadlines" in section.content
    assert {c.paragraph_id for c in section.citations} == {"p1", "p2", "p3"}


def test_fragmented_date_keeps_both_paragraphs():
    items = dates("The respondent must pay by 15 December", "2026.")
    item = next(i for i in items if i.category == C.EXPLICIT_DEADLINE)
    assert item.normalized_date == "2026-12-15"
    assert {e.paragraph_id for e in item.evidence} == {"p1", "p2"}


def test_linked_but_unverified_period_is_not_a_second_deadline():
    items = dates("The respondent must pay by 15 December 2026.",
                  "This payment must be completed within 30 days from the date of the order.")
    assert len(items) == 1
    assert items[0].category == C.EXPLICIT_DEADLINE
    assert items[0].related_expressions
    assert items[0].requires_external_verification


def test_incomplete_dates_and_local_written_dates():
    assert normalize_date_string("१५ डिसेंबर २०२६") == "2026-12-15"
    items = dates("The hearing is on 15 December.", "खरेदी १० मार्च २०२६ रोजी झाली.")
    assert any(i.category == C.UNCERTAIN_DATE and i.normalized_date is None for i in items)
    assert any(i.category == C.PAST_DATE and i.normalized_date == "2026-03-10" for i in items)


def test_conflicting_linked_dates_remain_visible_for_review():
    items = dates("This order dated 15 November 2026.",
                  "The respondent must pay by 20 December 2026.",
                  "This payment must be completed within 30 days from the date of the order.")
    deadlines = [i for i in items if i.category in (C.EXPLICIT_DEADLINE, C.RELATIVE_DEADLINE)]
    assert len(deadlines) == 2
    assert all(i.requires_external_verification for i in deadlines)


def test_alternative_deadlines_require_verification():
    items = dates("The respondent must pay by 15 December 2026 or 20 December 2026.")
    assert len(items) == 2
    assert all(i.category == C.UNCERTAIN_DATE and i.requires_external_verification for i in items)


@pytest.mark.parametrize("ending", [").", ")).", ");", "].", ".", ", subject to verification."])
def test_period_trigger_display_removes_prose_punctuation(ending):
    opening = "[" if "]" in ending else "("
    sentence = ("The respondent must pay by 15 December 2026 " + opening +
                "within 30 days from the date of this order" + ending)
    items = dates("This order dated 15 November 2026.", sentence)
    deadline = next(i for i in items if i.category == C.EXPLICIT_DEADLINE)
    assert deadline.trigger_event == "the date of this order"
    assert deadline.related_expressions == ["within 30 days from the date of this order"]
    assert any(sentence in e.text for e in deadline.evidence) or sentence in deadline.surrounding_sentence


@pytest.mark.parametrize("sentence,action", [
    ("A compliance reporting hearing is scheduled for 12 January 2027.", "compliance reporting hearing"),
    ("The compliance reporting hearing is listed on 12 January 2027.", "compliance reporting hearing"),
    ("The respondent must appear for the compliance reporting hearing on 12 January 2027.",
     "appear for compliance reporting hearing"),
    ("The next hearing is on 12 January 2027.", "hearing"),
])
def test_hearing_action_describes_proceeding(sentence, action):
    hearing = next(i for i in dates(sentence) if i.category == C.FUTURE_HEARING_DATE)
    assert hearing.action == action
    assert not hearing.requires_external_verification
    assert hearing.surrounding_sentence == sentence


@pytest.mark.parametrize("sentence", [
    "Within twenty days of installation, on 30 March 2026, the compressor failed completely.",
    "The compressor failed on 30 March 2026, within twenty days of installation.",
    "The compressor failed within 20 days of installation on 30 March 2026.",
    "On 30 March 2026, within twenty days after installation, the compressor failed.",
])
def test_dated_historical_period_is_context_not_an_obligation(sentence):
    items = dates(sentence)
    assert len(items) == 1
    assert items[0].category == C.PAST_DATE
    assert items[0].normalized_date == "2026-03-30"
    assert not items[0].requires_external_verification
    assert items[0].surrounding_sentence == sentence
    assert sentence in items[0].evidence[0].text


def test_real_receipt_obligation_is_not_suppressed_by_historical_date():
    items = dates("The respondent received the notice on 1 November 2026, "
                  "and must file within 15 days of receipt of the notice.")
    assert any(i.category in (C.RELATIVE_DEADLINE, C.EVENT_DEPENDENT_DEADLINE) for i in items)


def test_consumer_judgment_source_linked_dates():
    from app.ingestion.pdf_parser import parse_pdf_document

    path = Path(__file__).resolve().parents[2] / "data" / "raw" / "sample_consumer_judgment.pdf"
    doc = parse_pdf_document(path.read_bytes(), path.name, "consumer_dates")
    items = extract_deadlines_from_document(doc, date(2026, 12, 10)).items
    deadline = next(i for i in items if i.category == C.EXPLICIT_DEADLINE)
    assert deadline.normalized_date == "2026-12-15"
    assert deadline.trigger_event == "the date of this order"
    assert deadline.related_expressions == ["within 30 days from the date of this order"]
    hearing = next(i for i in items if i.category == C.FUTURE_HEARING_DATE)
    assert hearing.normalized_date == "2027-01-12"
    assert hearing.action == "compliance reporting hearing"
    historical = [i for i in items if "compressor failed" in i.surrounding_sentence]
    assert len(historical) == 1 and historical[0].category == C.PAST_DATE
    assert not historical[0].requires_external_verification
    assert any("Within twenty days of installation" in e.text for e in historical[0].evidence)
    assert any(i.category == C.INTEREST_CALCULATION_DATE and i.normalized_date == "2026-04-02" for i in items)
    summary = summarize_parsed_document(doc)
    content = next(s.content for s in summary.sections if s.key == "important_dates")
    assert "compliance reporting hearing" in content
    assert "the date of this order)" not in content
    assert "Within twenty days of installation" not in content


def test_browser_text_endpoint_uses_same_classifier():
    from fastapi.testclient import TestClient
    from app.main import app

    doc = document("This order dated 15 November 2026.",
                   "The respondent must pay by 15 December 2026.",
                   "The respondent must pay within 30 days from the date of the order.")
    with TestClient(app) as client:
        token = client.post("/api/v1/auth/session").json()["session_token"]
        response = client.post("/api/v1/deadlines/extract-text",
                               headers={"X-Session-Token": token},
                               json={"document_id": doc.document_id,
                                     "paragraphs": [p.model_dump(mode="json") for p in doc.paragraphs]})
    assert response.status_code == 200
    items = response.json()["items"]
    deadline = next(i for i in items if i["category"] == "explicit_deadline")
    assert deadline["related_expressions"]
    assert {e["paragraph_id"] for e in deadline["evidence"]} == {"p1", "p2", "p3"}


def test_uploaded_pdf_summary_and_deadline_api_agree():
    import pymupdf
    from fastapi.testclient import TestClient
    from app.main import app

    lines = [
        "FACTS",
        "The appliance was purchased on 10 March 2026.",
        "The compressor failed on 30 March 2026.",
        "Complaints were filed on 2 April 2026 and 18 April 2026.",
        "FINAL ORDER",
        "This order dated 15 November 2026.",
        "The respondent must pay on or before 15 December 2026.",
        "This payment must be completed within 30 days from the date of the order.",
        "Interest at 9% on Rs. 5000 runs from 2 April 2026 until payment.",
        "The next hearing is on 12 January 2027.",
    ]
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for i, line in enumerate(lines):
            page.insert_text((50, 60 + i * 28), line)
        data = pdf.tobytes()
    with TestClient(app) as client:
        token = client.post("/api/v1/auth/session").json()["session_token"]
        headers = {"X-Session-Token": token}
        upload = client.post("/api/v1/documents/upload", headers=headers,
                             files={"file": ("fiction.pdf", data, "application/pdf")})
        assert upload.status_code in (200, 201, 202)
        doc_id = upload.json()["document_id"]
        result = client.post("/api/v1/deadlines/extract", headers=headers, json={"document_id": doc_id})
        result.raise_for_status()
        items = result.json()["items"]
        deadline = next(i for i in items if i["category"] == "explicit_deadline")
        assert deadline["normalized_date"] == "2026-12-15" and deadline["related_expressions"]
        assert not any(i["category"] == "event_dependent_deadline" for i in items)
        assert any(i["category"] == "interest_calculation_date" for i in items)
        assert any(i["category"] == "past_date" and i["normalized_date"] == "2026-03-30" for i in items)
        summary = client.get(f"/api/v1/documents/{doc_id}/summary?language=en", headers=headers)
        summary.raise_for_status()
        section = next(s for s in summary.json()["sections"] if s["key"] == "important_dates")
        assert "2026-12-15" in section["content"] or "15 December 2026" in section["content"]
        assert "Scheduled proceedings" in section["content"]
