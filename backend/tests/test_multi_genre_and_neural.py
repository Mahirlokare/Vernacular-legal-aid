"""Integration tests for PDF table extraction, multi-genre legal documents, RapidOCR, and CPU neural models."""

from __future__ import annotations

import io
import math
import os
import re
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from app.ai_core.summarizer import summarize_parsed_document  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.core.services import get_provider_diagnostics  # noqa: E402
from app.ingestion.ocr import is_rapidocr_available  # noqa: E402
from app.ingestion.pdf_parser import parse_pdf_document  # noqa: E402
from app.processing.translator import NLLBLocalTranslator  # noqa: E402
from app.retrieval.embeddings import SentenceTransformerEmbeddingProvider  # noqa: E402
from app.retrieval.reranker import CrossEncoderReranker  # noqa: E402
from app.schemas.document import ExtractionMethod, LegalDocumentType, LegalSectionType  # noqa: E402
from app.schemas.retrieval import RetrievedPassage  # noqa: E402

RAW_DIR = PROJECT_ROOT / "data" / "raw"


def test_structured_pdf_table_extraction_without_duplication() -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 50), "EVIDENCE CONSIDERED:", fontsize=11)

    # Draw a 3x3 bordered table so PyMuPDF find_tables() detects crisp rows and columns
    x_cols = [50, 150, 390, 540]
    y_rows = [80, 110, 140, 170]
    shape = page.new_shape()
    for y in y_rows:
        shape.draw_line((x_cols[0], y), (x_cols[-1], y))
    for x in x_cols:
        shape.draw_line((x, y_rows[0]), (x, y_rows[-1]))
    shape.finish(color=(0, 0, 0), width=1)
    shape.commit()

    table_data = [
        ("Exhibit", "Particulars", "Amount"),
        ("C-1", "Purchase Invoice BC-24", "I18,750"),
        ("C-2", "Installation Receipt", "I650"),
    ]
    for r_idx, row in enumerate(table_data):
        for c_idx, cell in enumerate(row):
            page.insert_text((x_cols[c_idx] + 6, y_rows[r_idx] + 19), cell, fontsize=9)

    pdf_bytes = doc.tobytes()
    doc.close()

    parsed = parse_pdf_document(pdf_bytes, "table_doc.pdf", "doc_tbl_1")
    joined = "\n".join(p.original_text for p in parsed.paragraphs)
    assert "Exhibit | Particulars | Amount" in joined
    assert "₹18,750" in joined
    assert "₹650" in joined
    # Ensure raw text blocks inside the table did NOT duplicate row C-1 twice
    c1_rows = [p for p in parsed.paragraphs if "BC-24" in p.original_text]
    assert len(c1_rows) == 1
    assert c1_rows[0].section_type == LegalSectionType.EVIDENCE


def test_multi_genre_legal_document_classification_and_summaries() -> None:
    # 1. Sample Consumer Order
    p_cons = parse_pdf_document(
        (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes(),
        "sample_consumer_judgment.pdf",
        "genre_cons",
    )
    assert p_cons.document_type == LegalDocumentType.CONSUMER_ORDER

    # 2. Sample Legal Notice
    p_notice = parse_pdf_document(
        (RAW_DIR / "sample_legal_notice.pdf").read_bytes(),
        "sample_legal_notice.pdf",
        "genre_notice",
    )
    assert p_notice.document_type == LegalDocumentType.LEGAL_NOTICE
    s_notice = summarize_parsed_document(p_notice, target_language="en")
    pm_notice = next(s for s in s_notice.sections if s.key == "practical_meaning").content
    assert "Legal Notice" in pm_notice

    # 3. Sample Headingless Order
    p_head = parse_pdf_document(
        (RAW_DIR / "sample_headingless_order.pdf").read_bytes(),
        "sample_headingless_order.pdf",
        "genre_head",
    )
    assert p_head.document_type == LegalDocumentType.HEADINGLESS_ORDER

    # 4. Programmatic FIR Report
    doc_fir = pymupdf.open()
    pg = doc_fir.new_page()
    pg.insert_textbox(
        pymupdf.Rect(45, 45, 550, 790),
        "FIRST INFORMATION REPORT\n"
        "FIR No. 0142/2026\nPolice Station: Shivajinagar, Pune\n"
        "Informant: Arvind Deshmukh\nDetails of Accused: Unknown cyber fraudster\n"
        "ACT AND SECTIONS:\nSection 318(4) BNS and Section 66D Information Technology Act, 2000.\n"
        "OCCURRENCE OF OFFENCE:\nOn 12 February 2026 an unauthorized UPI debit of Rs. 35,000/- occurred.\n",
        fontsize=10,
    )
    fir_bytes = doc_fir.tobytes()
    doc_fir.close()
    p_fir = parse_pdf_document(fir_bytes, "fir_0142.pdf", "genre_fir")
    assert p_fir.document_type == LegalDocumentType.FIR_REPORT
    s_fir = summarize_parsed_document(p_fir, target_language="en")
    assert "First Information Report" in next(s for s in s_fir.sections if s.key == "practical_meaning").content

    # 5. Programmatic Rental / Leave & License Agreement
    doc_rent = pymupdf.open()
    pg_r = doc_rent.new_page()
    pg_r.insert_textbox(
        pymupdf.Rect(45, 45, 550, 790),
        "LEAVE AND LICENSE AGREEMENT\n"
        "Licensor: Sunita Verma\nLicensee: Rohit Joshi\n"
        "MONTHLY RENT:\nMonthly license fee shall be Rs. 22,000/- with security deposit Rs. 80,000/-.\n"
        "TERMINATION NOTICE PERIOD:\nEither party may terminate by giving 30 days written notice after the 6-month lock-in period.\n",
        fontsize=10,
    )
    rent_bytes = doc_rent.tobytes()
    doc_rent.close()
    p_rent = parse_pdf_document(rent_bytes, "rent_agreement.pdf", "genre_rent")
    assert p_rent.document_type == LegalDocumentType.RENTAL_AGREEMENT
    s_rent = summarize_parsed_document(p_rent, target_language="en")
    assert "Rental" in next(s for s in s_rent.sections if s.key == "practical_meaning").content


def test_real_rapidocr_extracts_scanned_image_pdf_without_tesseract() -> None:
    assert is_rapidocr_available() is True

    # Render synthetic scan image (no digital PDF text objects)
    img = Image.new("RGB", (1400, 500), "white")
    draw = ImageDraw.Draw(img)
    draw.text(
        (60, 80),
        "BEFORE THE CONSUMER COMMISSION PUNE\n"
        "FINAL ORDER:\n"
        "Opposite Party must refund Rs. 15,000 within 30 days.",
        fill="black",
        font_size=34,
    )
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=300)
    page.insert_image(pymupdf.Rect(20, 20, 575, 280), stream=buf.getvalue())
    scanned_bytes = doc.tobytes()
    doc.close()

    parsed = parse_pdf_document(scanned_bytes, "real_scan.pdf", "doc_rapid_scan")
    assert parsed.ocr_pages == [1]
    assert parsed.has_usable_text is True
    assert any(p.extraction_method in (ExtractionMethod.RAPIDOCR, ExtractionMethod.TESSERACT_OCR) for p in parsed.paragraphs)
    combined = " ".join(p.original_text for p in parsed.paragraphs)
    assert "15" in combined and "refund" in combined.lower()


def test_local_cpu_neural_stack_embeddings_reranker_and_nllb_translation() -> None:
    # 1. Multilingual E5-base CPU embeddings
    embedder = SentenceTransformerEmbeddingProvider("intfloat/multilingual-e5-base")
    assert embedder.dimension == 768
    doc_vec = embedder.embed_documents(["The Commission directed the Opposite Party to refund Rs. 42,500/- with 9% interest."])[0]
    q_hi_vec = embedder.embed_query("आयोग ने विपक्षी पक्ष को कितनी राशि वापस करने का आदेश दिया?")
    cos_sim = sum(a * b for a, b in zip(doc_vec, q_hi_vec)) / (
        math.sqrt(sum(a * a for a in doc_vec)) * math.sqrt(sum(b * b for b in q_hi_vec))
    )
    assert cos_sim > 0.65

    # 2. Cross-encoder reranker with legal section guardrails
    reranker = CrossEncoderReranker("cross-encoder/ms-marco-MiniLM-L-6-v2")
    claim_p = RetrievedPassage(
        chunk_id="c_claim", document_id="d1", page_number=1, paragraph_id="p_1_1",
        section_type="relief_claimed",
        original_text="The Complainant demanded Rs. 5,00,000/- refund and compensation.",
    )
    order_p = RetrievedPassage(
        chunk_id="c_order", document_id="d1", page_number=2, paragraph_id="p_2_1",
        section_type="final_order",
        original_text="The Opposite Party is directed to refund Rs. 42,500/- and pay Rs. 5,000/- costs.",
    )
    ranked = reranker.rerank("What refund did the Commission direct in the final order?", [claim_p, order_p], top_k=2)
    assert ranked[0].chunk_id == "c_order"

    # 3. NLLB-200 distilled 600M offline EN -> HI & EN -> MR translation preserving protected legal entities
    nllb = NLLBLocalTranslator("facebook/nllb-200-distilled-600M")
    src = "Opposite Party is directed to refund Rs. 42,500/- before 15 December 2026."
    res_hi = nllb.translate(src, source_lang="en", target_lang="hi")
    assert res_hi.is_fallback is False
    assert "42,500" in res_hi.translated_text
    assert "15 December 2026" in res_hi.translated_text
    assert len(re.findall(r"[\u0900-\u097F]", res_hi.translated_text)) >= 10

    res_mr = nllb.translate(src, source_lang="en", target_lang="mr")
    assert res_mr.is_fallback is False
    assert "42,500" in res_mr.translated_text
    assert "15 December 2026" in res_mr.translated_text
    assert len(re.findall(r"[\u0900-\u097F]", res_mr.translated_text)) >= 10

    # 4. Provider diagnostics confirms ready_local_neural when local neural settings are enabled
    prev = {
        "EMBEDDING_PROVIDER": os.environ.get("EMBEDDING_PROVIDER"),
        "RERANKER_PROVIDER": os.environ.get("RERANKER_PROVIDER"),
        "TRANSLATION_PROVIDER": os.environ.get("TRANSLATION_PROVIDER"),
    }
    try:
        os.environ["EMBEDDING_PROVIDER"] = "sentence_transformers"
        os.environ["RERANKER_PROVIDER"] = "cross_encoder"
        os.environ["TRANSLATION_PROVIDER"] = "nllb_local"
        get_settings.cache_clear()
        diag = get_provider_diagnostics(get_settings())
        assert diag["readiness"] == "ready_local_neural"
        assert diag["providers"]["ocr"]["available"] is True
    finally:
        for k, v in prev.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()
