"""PDF parsing pipeline preserving page boundaries, paragraph order, and OCR fallback."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import List, Optional

import pymupdf

from app.ingestion.ocr import OcrCallable, run_ocr_on_page
from app.ingestion.structure_detector import detect_legal_structure
from app.ingestion.validator import validate_pdf_bytes
from app.schemas.document import (
    BoundingBox,
    ExtractedParagraph,
    ExtractionError,
    ExtractionMethod,
    ParsedDocument,
)


MIN_DIGITAL_CHARS_PER_PAGE = 25


def _clean_block_text(raw_text: str) -> str:
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw_text.splitlines()]
    return " ".join(ln for ln in lines if ln).strip()


def parse_pdf_document(
    content: bytes,
    filename: str,
    document_id: str,
    raw_save_path: Optional[Path] = None,
    extracted_json_path: Optional[Path] = None,
    ocr_fn: Optional[OcrCallable] = None,
    max_bytes: Optional[int] = None,
) -> ParsedDocument:
    """Validate, persist raw PDF separately, extract digital/OCR paragraphs, and detect legal sections."""
    safe_name = validate_pdf_bytes(content, filename=filename, max_bytes=max_bytes)

    if raw_save_path is not None:
        raw_save_path.parent.mkdir(parents=True, exist_ok=True)
        raw_save_path.write_bytes(content)

    paragraphs: List[ExtractedParagraph] = []
    ocr_pages: List[int] = []
    errors: List[ExtractionError] = []
    order_counter = 0

    with pymupdf.open(stream=content, filetype="pdf") as doc:
        page_count = doc.page_count
        for page_idx in range(page_count):
            page_number = page_idx + 1
            page = doc[page_idx]
            raw_blocks = page.get_text("blocks")
            # Sort top-to-bottom, left-to-right for deterministic reading order
            text_blocks = [
                blk for blk in raw_blocks
                if len(blk) >= 7 and blk[6] == 0 and _clean_block_text(blk[4])
            ]
            text_blocks.sort(key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)))

            digital_char_count = sum(len(_clean_block_text(blk[4])) for blk in text_blocks)
            if digital_char_count >= MIN_DIGITAL_CHARS_PER_PAGE:
                for local_idx, blk in enumerate(text_blocks, start=1):
                    text = _clean_block_text(blk[4])
                    if not text:
                        continue
                    para_id = f"p_{page_number}_{local_idx:03d}"
                    paragraphs.append(
                        ExtractedParagraph(
                            document_id=document_id,
                            page_number=page_number,
                            paragraph_id=para_id,
                            order_index=order_counter,
                            original_text=text,
                            bbox=BoundingBox(
                                x0=round(float(blk[0]), 2),
                                y0=round(float(blk[1]), 2),
                                x1=round(float(blk[2]), 2),
                                y1=round(float(blk[3]), 2),
                            ),
                            extraction_method=ExtractionMethod.PYMUPDF,
                            ocr_confidence=None,
                        )
                    )
                    order_counter += 1
            else:
                ocr_pages.append(page_number)
                ocr_blocks, method, err = run_ocr_on_page(page, page_number=page_number, ocr_fn=ocr_fn)
                if err is not None:
                    errors.append(err)
                for local_idx, oblk in enumerate(ocr_blocks, start=1):
                    para_id = f"p_{page_number}_{local_idx:03d}"
                    paragraphs.append(
                        ExtractedParagraph(
                            document_id=document_id,
                            page_number=page_number,
                            paragraph_id=para_id,
                            order_index=order_counter,
                            original_text=oblk.text,
                            bbox=oblk.bbox,
                            extraction_method=method,
                            ocr_confidence=oblk.confidence,
                        )
                    )
                    order_counter += 1

    has_usable_text = any(len(p.original_text.strip()) > 0 for p in paragraphs)
    if not has_usable_text and not errors:
        errors.append(
            ExtractionError(
                page_number=None,
                stage="extraction",
                message="No usable text could be extracted from the PDF document.",
            )
        )

    paragraphs, sections = detect_legal_structure(paragraphs)

    parsed = ParsedDocument(
        document_id=document_id,
        filename=safe_name,
        page_count=page_count,
        has_usable_text=has_usable_text,
        ocr_pages=ocr_pages,
        paragraphs=paragraphs,
        sections=sections,
        errors=errors,
    )

    if extracted_json_path is not None:
        extracted_json_path.parent.mkdir(parents=True, exist_ok=True)
        extracted_json_path.write_text(parsed.model_dump_json(indent=2), encoding="utf-8")

    return parsed
