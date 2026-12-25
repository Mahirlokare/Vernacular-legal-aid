"""Regression suite for Document A, Document B structural patterns, and unseen multi-party legal PDFs."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.ai_core.citation_grounder import verify_and_ground_answer  # noqa: E402
from app.ai_core.qa_engine import GroundedQAEngine  # noqa: E402
from app.ai_core.summarizer import summarize_parsed_document  # noqa: E402
from app.ingestion.pdf_parser import normalize_currency_glyphs, parse_pdf_document  # noqa: E402
from app.main import app  # noqa: E402
from app.processing.chunker import chunk_parsed_document  # noqa: E402
from app.retrieval.hybrid_retriever import HybridRetriever  # noqa: E402
from app.retrieval.qdrant_store import QdrantStore  # noqa: E402
from app.schemas.deadline import DateCategory  # noqa: E402
from app.schemas.document import LegalSectionType  # noqa: E402
from app.schemas.qa import QARequest  # noqa: E402
from app.schemas.retrieval import RetrievedPassage  # noqa: E402
from app.tools.complaint_generator import extract_candidate_complaint_facts  # noqa: E402
from app.tools.deadline_extractor import extract_deadlines_from_document  # noqa: E402
from scripts.index_external_sources import index_external_sources  # noqa: E402

RAW_DIR = PROJECT_ROOT / "data" / "raw"


def _build_multi_op_five_direction_order_pdf() -> bytes:
    """Create an in-memory multi-OP 5-direction PDF exercising all Document B failure modes without hardcoding."""
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_textbox(
        pymupdf.Rect(45, 45, 550, 790),
        "BEFORE THE DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION, PUNE DISTRICT, MAHARASHTRA\n"
        "Consumer Complaint No. 118 of 2025\n"
        "Complainant: Meera Joshi\n"
        "Opposite Party 1: Northstar Home Appliances Private Limited\n"
        "Opposite Party 2: BrightCart Retail\n"
        "Filing Date: 14 February 2025. Order Date: 5 December 2026.\n"
        "FACTS OF THE CASE:\n"
        "The Complainant purchased a Northstar AquaHeat 8-litre electric water heater on 20 November 2024 (20/11/2024) "
        "vide Invoice No. BC-24-11872 for product price I18,750 and installation charges I650, making total amount paid I19,400. "
        "Delivery occurred on 24 November 2024 with a two-year warranty. "
        "The heater stopped heating on 9 January 2025. After technician visit on 16 January 2025 under service ticket NS-77104, "
        "a thermostat fault was recorded and replacement was promised but never supplied despite email dated 3 February 2025. "
        "Complainant incurred temporary equipment expense I2,300.\n"
        "RELIEF CLAIMED:\n"
        "The Complainant seeks refund of I18,750, installation reimbursement I650, compensation I7,500, and complaint expenses I3,000.\n"
        "ARGUMENTS:\n"
        "BrightCart Retail contended servicing was the manufacturer's obligation. Northstar stated no second appointment was given.\n",
        fontsize=9,
    )
    p2 = doc.new_page()
    p2.insert_textbox(
        pymupdf.Rect(45, 45, 550, 790),
        "EVIDENCE CONSIDERED:\n"
        "C-1: Purchase invoice BC-24-11872, I18,750 dated 20/11/2024.\n"
        "C-2: Installation receipt, I650.\n"
        "C-3: Service ticket NS-77104, thermostat fault.\n"
        "C-4: Email correspondence dated 25 January 2025 and 3 February 2025.\n"
        "C-5: Temporary heater receipt, I2,300.\n"
        "FINDINGS:\n"
        "The Commission found that the invoice and installation receipt established payment and no replacement dispatch record or completed repair report was produced.\n"
        "The unresolved product defect and inadequate service response were established.\n"
        "FINAL ORDER:\n"
        "The complaint is partly allowed with the following five directions:\n"
        "1. Northstar Home Appliances Private Limited must refund I18,750.\n"
        "2. Northstar Home Appliances Private Limited and BrightCart Retail must jointly reimburse I650 towards installation charges.\n"
        "3. Northstar Home Appliances Private Limited must reimburse I2,300 towards temporary equipment expense.\n"
        "4. The manufacturer must pay I5,000 as compensation.\n"
        "5. Both opposite parties must jointly pay I2,000 towards complaint expenses.\n"
        "Total ordered payment: I28,700.\n"
        "IMPORTANT DATES AND COMPLIANCE:\n"
        "The amounts must be paid within 30 days from the date each respective opposite party receives a copy of the order.\n"
        "The actual receipt date is not stated.\n"
        "Next listing: 18 January 2027, solely to verify compliance.\n",
        fontsize=9,
    )
    out = doc.tobytes()
    doc.close()
    return out


def _build_unseen_six_direction_state_order_pdf() -> bytes:
    """Create a completely unseen 3-OP State Commission order with 6 directions and interest-start date."""
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_textbox(
        pymupdf.Rect(45, 45, 550, 790),
        "BEFORE THE STATE CONSUMER DISPUTES REDRESSAL COMMISSION, KARNATAKA\n"
        "Consumer Complaint No. 402 of 2025\n"
        "Complainant: Rajeshwari Nair\n"
        "Opposite Party 1: Apex Solar Energy Pvt. Ltd.\n"
        "Opposite Party 2: Metro Grid Installers LLP\n"
        "Opposite Party 3: TrustShield Warranty Services\n"
        "FACTS OF THE CASE:\n"
        "Complainant bought an Apex Hybrid Solar Inverter on 14 August 2024 for product price I55,000 and paid total amount paid I58,500.\n"
        "FINAL ORDER:\n"
        "1. Apex Solar Energy Pvt. Ltd. must refund Rs. 55,000.\n"
        "2. Metro Grid Installers LLP must reimburse Rs. 3,500 installation fees.\n"
        "3. TrustShield Warranty Services must pay Rs. 4,000 service penalty.\n"
        "4. Opposite Party 1 must pay 9% annual interest from 02 April 2026.\n"
        "5. All three opposite parties must pay Rs. 10,000 compensation.\n"
        "6. Both installers must pay Rs. 2,500 litigation expenses.\n",
        fontsize=9,
    )
    out = doc.tobytes()
    doc.close()
    return out


def test_currency_glyph_normalization_preserves_normal_text() -> None:
    sample = (
        "In this matter under Section I and Exhibit I-1, invoice BC-24 shows product price I18,750, "
        "installation charges I650, temporary expense I2,300, and Form I650 certificate."
    )
    cleaned = normalize_currency_glyphs(sample)
    assert "₹18,750" in cleaned
    assert "₹650" in cleaned
    assert "₹2,300" in cleaned
    assert "In this matter" in cleaned
    assert "Section I" in cleaned
    assert "Exhibit I-1" in cleaned
    assert "Form I650" in cleaned


def test_doc_b_structure_summary_qa_multilingual_absence_and_metrics() -> None:
    pdf_bytes = _build_multi_op_five_direction_order_pdf()
    parsed = parse_pdf_document(pdf_bytes, "Fictional_Order_Test.pdf", "doc_b_reg")

    # 1. Structure & Currency check: C-1..C-5 belong to EVIDENCE, NOT COURT_REASONING
    sec_types = {p.section_type for p in parsed.paragraphs}
    assert LegalSectionType.EVIDENCE in sec_types
    assert LegalSectionType.FINDINGS in sec_types
    assert LegalSectionType.FINAL_ORDER in sec_types

    # 2. Summary completeness check
    summary = summarize_parsed_document(parsed, target_language="en")
    by_key = {s.key: s for s in summary.sections}
    assert "C-1:" not in by_key["court_reasoning"].content
    assert "C-1:" in by_key["evidence"].content
    assert "₹19,400" in by_key["facts"].content
    assert "₹2,300" in by_key["facts"].content

    for amt in ("18,750", "650", "2,300", "5,000", "2,000", "28,700"):
        assert amt in by_key["final_order"].content

    final_order_text = by_key["final_order"].content.lower()
    practical_text = by_key["practical_meaning"].content.lower()
    direction_lines = final_order_text.splitlines()

    assert any("northstar" in line and "18,750" in line for line in direction_lines)
    assert any("northstar" in line and "2,300" in line for line in direction_lines)
    assert any("manufacturer" in line and "5,000" in line for line in direction_lines)
    assert any(
        "northstar" in line and "brightcart" in line
        and "jointly" in line and "650" in line
        for line in direction_lines
    )
    assert any(
        "both opposite parties" in line and "jointly" in line and "2,000" in line
        for line in direction_lines
    )
    assert "30 days" in practical_text
    assert "receives" in practical_text or "receipt" in practical_text
    assert "actual receipt date is not recorded" in practical_text
    assert not any(
        "18 january 2027" in line and "payment deadline" in line
        for line in practical_text.splitlines()
    )

    assert by_key["practical_meaning"].content.strip() != by_key["final_order"].content.strip()
    assert "not stated" in " ".join(summary.uncertainties_and_missing_info).lower()
    assert "receipt" in " ".join(summary.uncertainties_and_missing_info).lower()

    # 3. Hybrid Retrieval + QA Engine tests
    store = QdrantStore(client=QdrantClient(":memory:"))
    index_external_sources(store=store)
    chunks = chunk_parsed_document(parsed, max_chunk_chars=650, overlap_paragraphs=1)
    store.index_user_chunks(chunks, owner_id="tester_1")
    engine = GroundedQAEngine(retriever=HybridRetriever(store=store))

    # 3a. All five final-order directions
    r_five = engine.answer_question(
        QARequest(
            question="What were the five directions issued by the Commission in its final order, including the amount and the party responsible for each payment?",
            document_id="doc_b_reg",
            language="en",
        ),
        owner_id="tester_1",
    )
    assert r_five.insufficient_evidence is False
    for amt in ("18,750", "650", "2,300", "5,000", "2,000"):
        assert amt in r_five.original_english_answer
    assert r_five.grounding is not None
    assert r_five.grounding.answer_status == "complete"
    assert r_five.grounding.question_coverage >= 0.85

    # 3b. Explicit-absence question MUST cite confirming paragraph
    r_abs = engine.answer_question(
        QARequest(
            question="On what exact date did Northstar receive a copy of the Commission's order?",
            document_id="doc_b_reg",
            language="en",
        ),
        owner_id="tester_1",
    )
    assert r_abs.insufficient_evidence is True
    assert r_abs.grounding is not None
    assert r_abs.grounding.answer_status == "explicit_absence"
    assert "not stated" in r_abs.original_english_answer.lower()
    assert len(r_abs.citations) >= 1

    # 3c. Hindi & Marathi party-name queries: retrieve Meera Joshi + both OPs, NO hybrid mangling, NO misleading 100%
    r_hi = engine.answer_question(
        QARequest(
            question="इस मामले में शिकायतकर्ता और दोनों विपक्षी पक्षों के नाम क्या हैं?",
            document_id="doc_b_reg",
            language="hi",
        ),
        owner_id="tester_1",
    )
    assert r_hi.insufficient_evidence is False
    assert "Meera Joshi" in r_hi.original_english_answer
    assert "Northstar" in r_hi.original_english_answer
    assert "BrightCart" in r_hi.original_english_answer
    assert "आत the" not in r_hi.answer
    assert r_hi.grounding is not None and r_hi.grounding.metrics_reliable is False

    r_mr = engine.answer_question(
        QARequest(
            question="या प्रकरणातील तक्रारदार आणि दोन्ही विरोधी पक्षांची नावे काय आहेत?",
            document_id="doc_b_reg",
            language="mr",
        ),
        owner_id="tester_1",
    )
    assert r_mr.insufficient_evidence is False
    assert "Meera Joshi" in r_mr.original_english_answer
    assert "Northstar" in r_mr.original_english_answer
    assert "BrightCart" in r_mr.original_english_answer


def test_partial_answer_separates_question_and_citation_coverage() -> None:
    p_comp = RetrievedPassage(
        chunk_id="c_comp",
        document_id="d_x",
        page_number=2,
        paragraph_id="p_2_010",
        section_type="important_dates",
        original_text="The amounts must be paid within 30 days from receipt of the order.",
    )
    rep = verify_and_ground_answer(
        candidate_answer="The amounts must be paid within 30 days from receipt of the order.",
        retrieved_passages=[p_comp],
        question="What were the five directions issued by the Commission in its final order, including the amount and the party responsible for each payment?",
    )
    assert rep.citation_completeness == 1.0
    assert rep.question_coverage is None
    assert rep.answer_status == "partial"
    assert rep.metrics_reliable is False
    assert len(rep.missing_question_aspects) >= 1


def test_doc_a_and_unseen_six_direction_and_deadlines() -> None:
    # 1. Document A: interest date 02 April 2026 must NOT be tagged EXPLICIT_DEADLINE or passed compliance deadline;
    #    Final Order & Compliance and Parties + Product Q&A must succeed!
    judgment_a = parse_pdf_document(
        (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes(),
        "sample_consumer_judgment.pdf",
        "doc_a_reg",
    )
    dl_a = extract_deadlines_from_document(judgment_a, reference_date=date(2026, 12, 10))
    april_items = [d for d in dl_a.items if d.normalized_date == "2026-04-02"]
    assert any(d.category == DateCategory.INTEREST_CALCULATION_DATE for d in april_items)
    assert not any("compliance date has passed" in d.reason.lower() for d in april_items)

    # 2. Unseen 3-OP 6-direction PDF: generalisation check
    parsed_u = parse_pdf_document(_build_unseen_six_direction_state_order_pdf(), "unseen_state_order.pdf", "doc_u_reg")
    sum_u = summarize_parsed_document(parsed_u, target_language="en")
    order_u = next(s for s in sum_u.sections if s.key == "final_order")
    for amt in ("55,000", "3,500", "4,000", "10,000", "2,500"):
        assert amt in order_u.content

    order_text_u = order_u.content.lower()
    assert "apex solar energy" in order_text_u and "55,000" in order_text_u
    assert "metro grid installers" in order_text_u and "3,500" in order_text_u
    assert "trustshield warranty services" in order_text_u and "4,000" in order_text_u
    assert "opposite party 1" in order_text_u and "9% annual interest" in order_text_u
    assert "02 april 2026" in order_text_u
    assert "all three opposite parties" in order_text_u and "10,000" in order_text_u
    assert "both installers" in order_text_u and "2,500" in order_text_u
    assert "payment deadline" not in order_text_u

    dl_u = extract_deadlines_from_document(parsed_u, reference_date=date(2026, 12, 10))
    assert any(d.normalized_date == "2026-04-02" and d.category == DateCategory.INTEREST_CALCULATION_DATE for d in dl_u.items)

    # 3. Doc A QA check: Parties + product & Final Order + compliance
    store = QdrantStore(client=QdrantClient(":memory:"))
    index_external_sources(store=store)
    store.index_user_chunks(chunk_parsed_document(judgment_a), owner_id="u_reg")
    engine = GroundedQAEngine(retriever=HybridRetriever(store=store))

    r_pp = engine.answer_question(
        QARequest(question="Who are the parties and what product was purchased?", document_id="doc_a_reg", language="en"),
        owner_id="u_reg",
    )
    assert r_pp.insufficient_evidence is False
    assert "Ramesh Kulkarni" in r_pp.original_english_answer
    assert "Zenith" in r_pp.original_english_answer

    r_fo = engine.answer_question(
        QARequest(question="Final Order and Compliance deadline", document_id="doc_a_reg", language="en"),
        owner_id="u_reg",
    )
    assert r_fo.insufficient_evidence is False
    assert "42,500" in r_fo.original_english_answer
    assert len(r_fo.citations) >= 1


def test_complaint_prefill_multi_op_and_draft_persistence_api() -> None:
    parsed_b = parse_pdf_document(_build_multi_op_five_direction_order_pdf(), "doc_b.pdf", "doc_b_cmp")
    facts = extract_candidate_complaint_facts(parsed_b)
    assert facts.suggested_fields["amount_paid_inr"] == "19,400"
    assert facts.financial_breakdown["product_price_inr"] == "18,750"
    assert facts.financial_breakdown["installation_charges_inr"] == "650"
    assert facts.financial_breakdown["total_amount_paid_inr"] == "19,400"
    assert facts.financial_breakdown["compensation_claimed_inr"] == "7,500"
    assert facts.financial_breakdown["compensation_awarded_inr"] == "5,000"
    assert len(facts.opposite_parties) == 2
    assert "amount_paid_inr" in facts.field_provenance

    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/session").json()["session_token"]
        headers = {"X-Session-Token": tok}

        gen = client.post(
            "/api/v1/complaints/generate",
            headers=headers,
            json={
                "confirmed_by_user": True,
                "confirmed_fields": {
                    "commission_level": "district",
                    "district_or_state_name": "Pune District",
                    "complainant_name": "Meera Joshi",
                    "opposite_party_name": "Northstar Home Appliances Pvt. Ltd.; BrightCart Retail",
                    "product_or_service": "Northstar AquaHeat 8-litre electric water heater",
                    "amount_paid_inr": "19,400",
                },
                "opposite_parties": [
                    {"name": "Northstar Home Appliances Pvt. Ltd.", "role": "Opposite Party 1", "address": "Pune"},
                    {"name": "BrightCart Retail", "role": "Opposite Party 2", "address": "Pune"},
                ],
            },
        )
        assert gen.status_code == 201
        created = gen.json()
        draft_id = created["draft_id"]

        upd = client.put(
            f"/api/v1/complaints/{draft_id}",
            headers=headers,
            json={"draft_text": created["draft_text"] + "\nVERIFIED CUSTOM EDIT NOTE."},
        )
        assert upd.status_code == 200

        lst = client.get("/api/v1/complaints", headers=headers)
        assert lst.status_code == 200
        assert any(d["draft_id"] == draft_id for d in lst.json())

        reopened = client.get(f"/api/v1/complaints/{draft_id}", headers=headers)
        assert reopened.status_code == 200
        assert "VERIFIED CUSTOM EDIT NOTE." in reopened.json()["draft_text"]
        assert "Opposite Party No. 1: Northstar" in reopened.json()["draft_text"]
        assert "Opposite Party No. 2: BrightCart" in reopened.json()["draft_text"]
