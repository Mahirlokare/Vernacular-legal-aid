"""Phase 7 tests for Deadline Extractor, NALSA Legal-Aid Rules Engine, and Complaint Draft Generator."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.ingestion.pdf_parser import parse_pdf_document
from app.schemas.complaint import ComplaintGenerateRequest
from app.schemas.deadline import DateCategory
from app.schemas.legal_aid import CourtForum, EligibilityOutcome, LegalAidCheckRequest
from app.tools.complaint_generator import (
    export_draft_to_docx,
    export_draft_to_pdf,
    extract_candidate_complaint_facts,
    generate_complaint_draft,
)
from app.tools.deadline_extractor import extract_deadlines_from_document
from app.tools.legal_aid_checker import evaluate_legal_aid_eligibility, load_nalsa_rules

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def test_deadline_extractor_classifies_explicit_hearing_past_and_conditional() -> None:
    ref = date(2026, 12, 10)

    # Consumer judgment: past purchase date, explicit 15 Dec 2026 deadline, future 12 Jan 2027 hearing
    judgment = parse_pdf_document(
        (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes(),
        "sample_consumer_judgment.pdf",
        "doc_dl_1",
    )
    res_j = extract_deadlines_from_document(judgment, reference_date=ref)
    cats = {item.category for item in res_j.items}
    assert DateCategory.PAST_DATE in cats
    assert DateCategory.EXPLICIT_DEADLINE in cats
    assert DateCategory.FUTURE_HEARING_DATE in cats
    assert all(item.paragraph_id and item.page_number >= 1 for item in res_j.items)

    # Legal notice: event-dependent "within 15 days from receipt" must NOT invent a calendar date
    notice = parse_pdf_document(
        (RAW_DIR / "sample_legal_notice.pdf").read_bytes(),
        "sample_legal_notice.pdf",
        "doc_dl_2",
    )
    res_n = extract_deadlines_from_document(notice, reference_date=ref)
    event_items = [i for i in res_n.items if i.category == DateCategory.EVENT_DEPENDENT_DEADLINE]
    assert len(event_items) >= 1
    assert event_items[0].normalized_date is None
    assert event_items[0].requires_external_verification is True

    # Document with no deadline: only historical past_date, zero explicit_deadline
    no_dl = parse_pdf_document(
        (RAW_DIR / "sample_no_deadline_order.pdf").read_bytes(),
        "sample_no_deadline_order.pdf",
        "doc_dl_3",
    )
    res_nd = extract_deadlines_from_document(no_dl, reference_date=ref)
    assert all(i.category == DateCategory.PAST_DATE for i in res_nd.items)


def test_nalsa_rules_cover_official_state_ut_schedule() -> None:
    rules = load_nalsa_rules()
    ceilings = rules["state_income_ceilings_inr"]
    assert len(ceilings) == 37
    assert ceilings["Maharashtra"]["general_ceiling_inr"] == 300000
    assert ceilings["Mizoram"]["general_ceiling_inr"] == 25000
    assert ceilings["Dadra & Nagar Haveli UT"]["general_ceiling_inr"] == 15000


def test_nalsa_income_ceiling_is_exclusive() -> None:
    # Section 12(h) uses "less than" the prescribed ceiling, not <=.
    below = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(
            state_or_ut="Maharashtra",
            eligibility_category="none",
            annual_income_inr=299999,
        )
    )
    at_ceiling = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(
            state_or_ut="Maharashtra",
            eligibility_category="none",
            annual_income_inr=300000,
        )
    )
    assert below.outcome == EligibilityOutcome.APPEARS_TO_MEET
    assert at_ceiling.outcome == EligibilityOutcome.DOES_NOT_APPEAR_TO_MEET


def test_nalsa_eligibility_rules_engine() -> None:
    # 1. Categorical exemption (woman) regardless of income
    woman_res = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(state_or_ut="Maharashtra", eligibility_category="woman", annual_income_inr=800000)
    )
    assert woman_res.outcome == EligibilityOutcome.APPEARS_TO_MEET
    assert "Section 12(c)" in woman_res.applicable_rule

    # 2. Income-based within Delhi ceiling (3,00,000)
    delhi_ok = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(state_or_ut="Delhi", eligibility_category="none", annual_income_inr=250000)
    )
    assert delhi_ok.outcome == EligibilityOutcome.APPEARS_TO_MEET

    # 3. Delhi senior citizen special ceiling (4,00,000)
    delhi_senior = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(
            state_or_ut="Delhi",
            eligibility_category="none",
            annual_income_inr=360000,
            special_status="senior_citizen",
        )
    )
    assert delhi_senior.outcome == EligibilityOutcome.APPEARS_TO_MEET

    # 4. Income above ceiling
    over_res = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(state_or_ut="Karnataka", eligibility_category="none", annual_income_inr=600000)
    )
    assert over_res.outcome == EligibilityOutcome.DOES_NOT_APPEAR_TO_MEET

    # 5. Supreme Court ceiling (5,00,000)
    sc_res = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(
            state_or_ut="Gujarat",
            court_forum=CourtForum.SUPREME_COURT,
            eligibility_category="none",
            annual_income_inr=450000,
        )
    )
    assert sc_res.outcome == EligibilityOutcome.APPEARS_TO_MEET

    # 6. Unrecognized location must NOT assume threshold -> MORE_INFO_REQUIRED
    unlisted_res = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(state_or_ut="Unknown Region", eligibility_category="none", annual_income_inr=200000)
    )
    assert unlisted_res.outcome == EligibilityOutcome.MORE_INFO_REQUIRED

    # 7. Missing income for non-exempt -> MORE_INFO_REQUIRED
    missing_inc = evaluate_legal_aid_eligibility(
        LegalAidCheckRequest(state_or_ut="Delhi", eligibility_category="none", annual_income_inr=None)
    )
    assert missing_inc.outcome == EligibilityOutcome.MORE_INFO_REQUIRED


def test_complaint_draft_requires_confirmation_flags_missing_and_exports() -> None:
    judgment = parse_pdf_document(
        (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes(),
        "sample_consumer_judgment.pdf",
        "doc_cmp_1",
    )
    extracted = extract_candidate_complaint_facts(judgment)
    assert extracted.suggested_fields["amount_paid_inr"] == "42,500"
    assert "complainant_address" in extracted.missing_required_fields
    assert "amount_paid_inr" in extracted.field_provenance

    # Must reject unconfirmed draft generation
    with pytest.raises(ValueError, match="User confirmation is required"):
        generate_complaint_draft(
            ComplaintGenerateRequest(confirmed_by_user=False, confirmed_fields={"complainant_name": "Ramesh"}),
            owner_id="u1",
        )

    # Confirmed draft with partial info flags missing fields cleanly and exports DOCX & PDF
    draft = generate_complaint_draft(
        ComplaintGenerateRequest(
            confirmed_by_user=True,
            document_id="doc_cmp_1",
            confirmed_fields={
                "district_or_state_name": "Pune",
                "complainant_name": "Ramesh Kulkarni",
                "opposite_party_name": "Zenith Electronics Pvt. Ltd.",
                "product_or_service": "Zenith Inverter Refrigerator ZR-320",
                "amount_paid_inr": "42,500",
            },
        ),
        owner_id="u1",
    )
    assert draft.is_preliminary is True
    assert draft.legally_reviewed is False
    assert draft.filed is False
    assert "PRELIMINARY DRAFT" in draft.draft_text
    assert "[MISSING: Complainant Complete Address & PIN]" in draft.draft_text
    assert "complainant_address" in draft.missing_fields

    docx_bytes = export_draft_to_docx(draft)
    assert docx_bytes[:2] == b"PK"  # Valid ZIP/DOCX container

    pdf_bytes = export_draft_to_pdf(draft)
    assert pdf_bytes.startswith(b"%PDF-")


def test_mixed_date_sentence_relief_role_and_context_complaint_facts() -> None:
    import pymupdf
    from app.schemas.document import ExtractionMethod, ExtractedParagraph, LegalSectionType, ParsedDocument

    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text(
        (50, 60),
        "IN THE DISTRICT CONSUMER COMMISSION, THANE\n"
        "Arjun Mehta v. Horizon Motors Ltd.\n"
        "FACTS OF THE CASE:\n"
        "The complainant purchased an electric scooter on 10.03.2024 vide Invoice No. HM-991 for Rs. 1,15,000/-.\n"
        "The battery failed on 22.05.2024 and replacement was refused.\n"
        "RELIEF CLAIMED:\n"
        "The complainant prayed for Rs. 5,00,000/- punitive compensation within 15 days.\n"
        "FINAL ORDER:\n"
        "Complainant paid Rs. 1,15,000 on 10.03.2024;\n"
        "Opposite Party is directed to refund Rs. 90,000/- on or before 15th May 2027.",
    )
    parsed = parse_pdf_document(doc.tobytes(), "horizon.pdf", "doc_horizon")
    doc.close()

    # 1. Mixed-date sentence + relief_claimed separation in DeadlineExtractor
    dl_res = extract_deadlines_from_document(parsed, reference_date=date(2026, 12, 10))
    by_expr = {i.original_expression: i for i in dl_res.items}
    assert by_expr["10.03.2024"].category == DateCategory.PAST_DATE
    assert by_expr["15th May 2027"].category == DateCategory.EXPLICIT_DEADLINE
    assert by_expr["15th May 2027"].normalized_date == "2027-05-15"
    # Timeline in RELIEF_CLAIMED must NOT become an EXPLICIT_DEADLINE
    assert all(
        i.category != DateCategory.EXPLICIT_DEADLINE
        for i in dl_res.items
        if "15 days" in i.original_expression
    )

    # 2. Complaint extractor picks purchase consideration (1,15,000) & date (10.03.2024), NOT award (90,000) or claim (5,00,000)
    facts = extract_candidate_complaint_facts(parsed)
    assert facts.suggested_fields["amount_paid_inr"] == "1,15,000"
    assert facts.suggested_fields["purchase_date"] == "10.03.2024"
    assert facts.suggested_fields["cause_of_action_date"] == "22.05.2024"
    assert "Arjun Mehta" in facts.suggested_fields.get("complainant_name", "")

    # 3. PDF export handles Unicode rupee symbol cleanly
    draft = generate_complaint_draft(
        ComplaintGenerateRequest(
            confirmed_by_user=True,
            confirmed_fields={
                "district_or_state_name": "Thane",
                "complainant_name": "Arjun Mehta",
                "opposite_party_name": "Horizon Motors Ltd.",
                "product_or_service": "Electric Scooter ₹1,15,000",
                "amount_paid_inr": "1,15,000",
            },
        ),
        owner_id="u_uni",
    )
    pdf_bytes = export_draft_to_pdf(draft)
    assert pdf_bytes.startswith(b"%PDF-")



def test_expired_explicit_deadline_remains_explicit_deadline() -> None:
    judgment = parse_pdf_document(
        (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes(),
        "sample_consumer_judgment.pdf",
        "doc_dl_expired",
    )

    result = extract_deadlines_from_document(
        judgment,
        reference_date=date(2026, 12, 17),
    )

    expired_deadlines = [
        item for item in result.items
        if item.normalized_date == "2026-12-15"
    ]

    assert len(expired_deadlines) >= 1
    assert any(
        item.category == DateCategory.EXPLICIT_DEADLINE
        and item.requires_external_verification is True
        for item in expired_deadlines
    )
