"""Phase 3 tests for PDF validation, PyMuPDF parsing, OCR fallback, and legal structure detection."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple, List

import pymupdf
import pytest
from PIL import Image

from app.ingestion.ocr import OcrBlock
from app.ingestion.pdf_parser import parse_pdf_document
from app.ingestion.validator import FileValidationError, validate_pdf_bytes
from app.schemas.document import ExtractionError, ExtractionMethod, LegalSectionType

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def test_validate_rejects_invalid_files() -> None:
    with pytest.raises(FileValidationError, match="PDF"):
        validate_pdf_bytes(b"hello", "notes.txt")

    with pytest.raises(FileValidationError, match="empty"):
        validate_pdf_bytes(b"", "empty.pdf")

    with pytest.raises(FileValidationError, match="maximum allowed size"):
        validate_pdf_bytes(b"%PDF-1.4 test", "big.pdf", max_bytes=5)

    with pytest.raises(FileValidationError, match="Invalid PDF signature"):
        validate_pdf_bytes(b"NOT_A_PDF", "fake.pdf")

    with pytest.raises(FileValidationError, match="Corrupted"):
        validate_pdf_bytes(b"%PDF-1.4\ncorrupted-garbage-bytes", "corrupt.pdf")


def test_parse_digital_judgment_preserves_pages_and_structure(tmp_path: Path) -> None:
    pdf_bytes = (RAW_DIR / "sample_consumer_judgment.pdf").read_bytes()
    raw_dest = tmp_path / "raw" / "sample.pdf"
    json_dest = tmp_path / "processed" / "sample.json"

    parsed = parse_pdf_document(
        content=pdf_bytes,
        filename="sample_consumer_judgment.pdf",
        document_id="doc_test_001",
        raw_save_path=raw_dest,
        extracted_json_path=json_dest,
    )

    assert raw_dest.exists()
    assert json_dest.exists()
    assert parsed.page_count == 2
    assert parsed.has_usable_text is True
    assert parsed.ocr_pages == []
    assert len(parsed.paragraphs) >= 10
    assert any(p.page_number == 1 for p in parsed.paragraphs)
    assert any(p.page_number == 2 for p in parsed.paragraphs)
    assert all(p.extraction_method == ExtractionMethod.PYMUPDF for p in parsed.paragraphs)
    assert all(p.bbox is not None for p in parsed.paragraphs)

    section_types = {s.section_type for s in parsed.sections}
    assert LegalSectionType.CASE_DETAILS in section_types
    assert LegalSectionType.FACTS in section_types
    assert LegalSectionType.FINAL_ORDER in section_types


def test_parse_headingless_marks_unknown_instead_of_inventing() -> None:
    pdf_bytes = (RAW_DIR / "sample_headingless_order.pdf").read_bytes()
    parsed = parse_pdf_document(
        content=pdf_bytes,
        filename="sample_headingless_order.pdf",
        document_id="doc_headingless",
    )
    assert parsed.has_usable_text is True
    # Must not fabricate Facts/Arguments/Issues headings when absent
    section_types = {s.section_type for s in parsed.sections}
    assert LegalSectionType.FACTS not in section_types
    assert LegalSectionType.UNKNOWN in section_types


def test_parse_scanned_pdf_triggers_ocr_and_preserves_page_numbers() -> None:
    pdf_bytes = (RAW_DIR / "sample_scanned_order.pdf").read_bytes()

    def fake_ocr(image: Image.Image, page_number: int) -> Tuple[List[OcrBlock], Optional[ExtractionError]]:
        assert image.width > 100
        return [
            OcrBlock(text="DISTRICT CONSUMER COMMISSION THANE", bbox=None, confidence=91.5),
            OcrBlock(text="Opposite Party is directed to refund Rs 2400 by 28 December 2026.", bbox=None, confidence=89.0),
        ], None

    parsed = parse_pdf_document(
        content=pdf_bytes,
        filename="sample_scanned_order.pdf",
        document_id="doc_scanned",
        ocr_fn=fake_ocr,
    )
    assert parsed.ocr_pages == [1]
    assert parsed.has_usable_text is True
    assert len(parsed.paragraphs) == 2
    assert parsed.paragraphs[0].page_number == 1
    assert parsed.paragraphs[0].extraction_method == ExtractionMethod.CUSTOM_OCR
    assert parsed.paragraphs[0].ocr_confidence == 91.5


def test_detects_empty_blank_pdf() -> None:
    doc = pymupdf.open()
    doc.new_page()
    blank_bytes = doc.tobytes()
    doc.close()

    def empty_ocr(_img: Image.Image, _pg: int) -> Tuple[List[OcrBlock], Optional[ExtractionError]]:
        return [], None

    parsed = parse_pdf_document(
        content=blank_bytes,
        filename="blank.pdf",
        document_id="doc_blank",
        ocr_fn=empty_ocr,
    )
    assert parsed.has_usable_text is False
    assert parsed.ocr_pages == [1]
    assert len(parsed.errors) >= 1
