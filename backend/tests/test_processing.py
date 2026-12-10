"""Phase 4 tests for structure-aware legal chunking and multilingual translation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.ingestion.pdf_parser import parse_pdf_document
from app.processing.chunker import chunk_parsed_document
from app.processing.languages import UnsupportedLanguageError, detect_language, validate_language
from app.processing.translator import translate_text
from app.schemas.document import LegalSectionType

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def test_structure_aware_chunking_preserves_sections_and_ids() -> None:
    pdf_bytes = (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes()
    parsed = parse_pdf_document(pdf_bytes, "sample_consumer_judgment.pdf", "doc_chunk_001")

    chunks_a = chunk_parsed_document(parsed, max_chunk_chars=600, overlap_paragraphs=1)
    chunks_b = chunk_parsed_document(parsed, max_chunk_chars=600, overlap_paragraphs=1)

    assert len(chunks_a) >= 4
    # Stable deterministic chunk IDs
    assert [c.chunk_id for c in chunks_a] == [c.chunk_id for c in chunks_b]
    # No duplicate chunk texts
    assert len({c.original_text for c in chunks_a}) == len(chunks_a)
    # Legal citations and dates extracted in metadata
    all_citations = [cit for c in chunks_a for cit in c.metadata.legal_citations]
    all_dates = [dt for c in chunks_a for dt in c.metadata.dates_mentioned]
    assert any("Section 35" in cit for cit in all_citations)
    assert any("15 December 2026" in dt for dt in all_dates)
    # Preserves page numbers and section hierarchy
    assert any(2 in c.metadata.page_numbers for c in chunks_a)


def test_chunking_headingless_document() -> None:
    pdf_bytes = (RAW_DIR / "sample_headingless_order.pdf").read_bytes()
    parsed = parse_pdf_document(pdf_bytes, "sample_headingless_order.pdf", "doc_head_004")
    chunks = chunk_parsed_document(parsed, max_chunk_chars=400)
    assert len(chunks) >= 1
    assert all(c.metadata.section_type == LegalSectionType.UNKNOWN for c in chunks)
    assert all(c.original_text for c in chunks)


def test_language_detection_and_unsupported_error() -> None:
    assert detect_language("What did the court order?") == "en"
    assert detect_language("न्यायालय ने क्या आदेश दिया?") == "hi"
    assert detect_language("न्यायालयाने काय आदेश दिला आहे?") == "mr"
    assert detect_language("நீதிமன்றம் என்ன உத்தரவு பிறப்பித்தது?") == "ta"

    assert validate_language("hi").flores_code == "hin_Deva"
    with pytest.raises(UnsupportedLanguageError, match="Unsupported language"):
        validate_language("fr")


def test_translation_preserves_legal_entities_and_original_text() -> None:
    sample = "Under Section 35 of Consumer Protection Act, 2019, Opposite Party is directed to pay Rs. 42,500/- before 15 December 2026."
    res_hi = translate_text(sample, target_lang="hi", source_lang="en")

    assert res_hi.original_text == sample
    assert "Section 35" in res_hi.translated_text
    assert "Rs. 42,500/-" in res_hi.translated_text
    assert "15 December 2026" in res_hi.translated_text
    assert "विपक्षी पक्ष" in res_hi.translated_text

    # Indic to English query translation
    q_hi = "किराये की सुरक्षा जमा राशि Rs. 90,000/- कब वापस होगी?"
    res_en = translate_text(q_hi, target_lang="en")
    assert res_en.source_language == "hi"
    assert "security deposit" in res_en.translated_text
    assert "Rs. 90,000/-" in res_en.translated_text
