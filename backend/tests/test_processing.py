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

    # Strict no-hybrid-glossary rule: when offline without LLM/neural translator, preserve clean English with honest notice
    assert res_hi.original_text == sample
    assert res_hi.translated_text == sample
    assert res_hi.is_fallback is True
    assert res_hi.translation_engine == "translation_unavailable_english_preserved"
    assert res_hi.warning is not None
    assert any("Section 35" in t for t in res_hi.preserved_terms)
    assert "Rs. 42,500/-" in res_hi.preserved_terms
    assert "15 December 2026" in res_hi.preserved_terms

    # Indic to English query normalization
    q_hi = "किराये की सुरक्षा जमा राशि Rs. 90,000/- कब वापस होगी?"
    res_en = translate_text(q_hi, target_lang="en")
    assert res_en.source_language == "hi"
    assert "security deposit" in res_en.translated_text
    assert "Rs. 90,000/-" in res_en.translated_text


def test_unseen_relief_claimed_not_classified_as_final_order() -> None:
    import pymupdf

    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text(
        (50, 60),
        "IN THE HIGH COURT OF DELHI\nW.P.(C) No. 1234 of 2024\n"
        "RELIEF CLAIMED:\nThe petitioner claims Rs. 5,00,000/- damages and seeks cancellation of termination order dated 12.01.2024.\n"
        "ISSUES FOR CONSIDERATION:\nWhether the termination order complied with natural justice.\n"
        "EVIDENCE CONSIDERED:\nShow-cause reply dated 18.02.2024 was examined.\n"
        "OPERATIVE ORDER:\nThe petition is partly allowed. Respondent is directed to pay Rs. 50,000/- compensation within 45 days.",
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    parsed = parse_pdf_document(pdf_bytes, "unseen_writ.pdf", "doc_unseen_writ")
    by_text = {para.original_text: para.section_type for para in parsed.paragraphs}
    relief_para = next(t for t in by_text if "5,00,000" in t)
    order_para = next(t for t in by_text if "50,000" in t)
    assert by_text[relief_para] == LegalSectionType.RELIEF_CLAIMED
    assert by_text[order_para] == LegalSectionType.FINAL_ORDER

    chunks = chunk_parsed_document(parsed, max_chunk_chars=600)
    assert any(c.metadata.paragraph_spans for c in chunks)
    all_refs = [r for c in chunks for r in c.metadata.case_references]
    assert any("W.P.(C) No. 1234 of 2024" in r for r in all_refs)


def test_oversized_paragraph_splits_cleanly_with_spans() -> None:
    from app.schemas.document import ExtractionMethod, ExtractedParagraph, ParsedDocument

    long_text = " ".join(
        [f"Sentence {i} states that the Respondent delayed possession by {i} months." for i in range(1, 35)]
    )
    parsed = ParsedDocument(
        document_id="doc_long_para",
        filename="long.pdf",
        page_count=1,
        has_usable_text=True,
        paragraphs=[
            ExtractedParagraph(
                document_id="doc_long_para",
                page_number=1,
                paragraph_id="p_1_001",
                order_index=0,
                original_text=long_text,
                extraction_method=ExtractionMethod.PYMUPDF,
                section_type=LegalSectionType.FACTS,
                section_heading="FACTS",
            )
        ],
    )
    chunks = chunk_parsed_document(parsed, max_chunk_chars=500, overlap_paragraphs=0)
    assert len(chunks) >= 3
    assert all(c.metadata.primary_paragraph_id == "p_1_001" for c in chunks)
    assert all(c.metadata.paragraph_spans[0].paragraph_id == "p_1_001" for c in chunks)
    # No mid-word or truncated period breaks
    assert all(c.original_text.endswith(".") for c in chunks)


def test_code_mixed_indic_detection_and_general_legal_preservation() -> None:
    # Code-mixed queries where English brand/product tokens outnumber Indic script chars
    assert detect_language("Zenith Electronics ने कितना refund देना है?") == "hi"
    assert detect_language("Respondent कंपनीला किती नुकसान भरपाई द्यावी लागेल?", hint="mr") == "mr"
    assert detect_language("ABC Motors என்ன compensation கொடுக்க வேண்டும்?") == "ta"

    # Protect general Indian Acts and numeric dates beyond Consumer Protection Act
    sample = "Under Section 19 of Right to Information Act, 2005, appellant paid Rs. 15,000 before 18.04.2026 in W.P.(C) No. 45/2025."
    res = translate_text(sample, target_lang="mr", source_lang="en")
    assert res.is_fallback is True
    assert res.warning is not None
    assert "Right to Information Act, 2005" in res.translated_text
    assert "18.04.2026" in res.translated_text
    assert "Rs. 15,000" in res.translated_text
    assert "W.P.(C) No. 45/2025" in res.translated_text


def test_llm_translator_restores_placeholders_without_modifying_entities() -> None:
    from unittest.mock import MagicMock
    from app.processing.translator import LLMTranslator

    fake_llm = MagicMock()
    fake_llm.invoke_prompt_safe.return_value = (
        "__TERM_0__ के तहत, प्रतिवादी को __TERM_2__ से पहले __TERM_1__ का भुगतान करने का निर्देश दिया गया।",
        "gemini",
        None,
    )
    translator = LLMTranslator(llm_client=fake_llm)
    text = "Under Section 166 of Motor Vehicles Act, 1988, respondent is directed to pay Rs. 3,50,000/- before 10 June 2027."
    res = translator.translate(text, source_lang="en", target_lang="hi")
    assert res.is_fallback is False
    assert res.warning is None
    assert "Section 166" in res.translated_text
    assert "Motor Vehicles Act, 1988" in res.translated_text
    assert "Rs. 3,50,000/-" in res.translated_text
    assert "10 June 2027" in res.translated_text


def test_llm_translator_disables_groq_fallback() -> None:
    from unittest.mock import MagicMock
    from app.processing.translator import LLMTranslator

    fake_llm = MagicMock()
    fake_llm.invoke_prompt_safe.return_value = (
        "अनुवादित पाठ",
        "gemini",
        None,
    )

    translator = LLMTranslator(llm_client=fake_llm)

    translator.translate(
        "The respondent must pay Rs. 10,000.",
        source_lang="en",
        target_lang="hi",
    )

    fake_llm.invoke_prompt_safe.assert_called_once()

    call_kwargs = fake_llm.invoke_prompt_safe.call_args.kwargs
    assert call_kwargs["allow_groq_fallback"] is False