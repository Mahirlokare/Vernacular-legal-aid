"""PDF parsing pipeline with column-aware reading order, header/footer cleanup, heading splitting, and OCR fallback."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pymupdf

from app.ingestion.ocr import OcrCallable, run_ocr_on_page
from app.ingestion.structure_detector import classify_legal_document_type, detect_legal_structure
from app.ingestion.validator import validate_pdf_bytes
from app.processing.languages import detect_language
from app.schemas.document import (
    BoundingBox,
    ExtractedParagraph,
    ExtractionError,
    ExtractionMethod,
    LegalDocumentType,
    ParsedDocument,
)

MIN_DIGITAL_CHARS_PER_PAGE = 25

_STANDALONE_PAGE_NUM_RE = re.compile(
    r"^(?:page\s+\d+(?:\s+of\s+\d+)?|-\s*\d+\s*-|\[\d+\]|\d{1,3})$",
    re.IGNORECASE,
)

_INLINE_HEADING_PREFIX_RE = re.compile(
    r"^((?:brief\s+)?facts(?:\s+of\s+the\s+case)?|background(?:\s+and\s+facts)?|case\s+background|"
    r"(?:legal\s+)?issues?(?:\s+(?:framed|for\s+(?:consideration|determination)))?|"
    r"reliefs?(?:\s+originally)?\s+claimed|reliefs?\s+sought|relief\s+prayed|prayer|"
    r"arguments?|submissions?|contentions?|response\s+of\s+(?:opposite\s+part(?:y|ies)|respondents?)|"
    r"evidence(?:\s+considered|\s+on\s+record|\s+produced)?|documentary\s+evidence|exhibits?(?:\s+considered)?|"
    r"(?:court\s+|commission(?:'s)?\s+)?findings?(?:\s+and\s+observations?)?|"
    r"relevant\s+laws?(?:\s+and\s+sections?)?|statutory\s+provisions?|applicable\s+law|"
    r"(?:court\s+)?reasoning|analysis|discussion|"
    r"final\s+order|operative\s+(?:order|part)|order(?:\s+and\s+judgment)?|decision|conclusion|directions?|"
    r"important\s+dates?(?:\s+and\s+compliance)?|deadlines?|compliance\s+(?:period|timeline|schedule))"
    r"\s*[:\-]\s+(.+)$",
    re.IGNORECASE | re.DOTALL,
)

_KNOWN_HEADING_LINE_RE = re.compile(
    r"^(?:(?:brief\s+)?facts(?:\s+of\s+the\s+case)?|background(?:\s+and\s+facts)?|case\s+background|"
    r"(?:legal\s+)?issues?(?:\s+(?:framed|for\s+(?:consideration|determination)))?|"
    r"reliefs?(?:\s+originally)?\s+claimed|reliefs?\s+sought|relief\s+prayed|prayer|"
    r"arguments?|submissions?|contentions?|written\s+version|reply\s+of\s+opposite\s+party|"
    r"evidence(?:\s+considered|\s+on\s+record|\s+produced)?|documentary\s+evidence|exhibits?(?:\s+considered)?|"
    r"(?:court\s+|commission(?:'s)?\s+)?findings?(?:\s+and\s+observations?)?|"
    r"relevant\s+laws?(?:\s+and\s+sections?)?|statutory\s+provisions?|applicable\s+law|"
    r"(?:court\s+)?reasoning|analysis|discussion|"
    r"final\s+order|operative\s+(?:order|part)|order(?:\s+and\s+judgment)?|decision|conclusion|directions?|"
    r"important\s+dates?(?:\s+and\s+compliance)?|deadlines?|compliance\s+(?:period|timeline|schedule)|"
    r"between|versus|vs\.?|parties|memo\s+of\s+parties|before\s+the\s+.+)$",
    re.IGNORECASE,
)

_CORRUPT_COMMA_RUPEE_RE = re.compile(
    r"(?<![A-Za-z0-9/\\-])(?:I|\uf052|\u20b9)\s*(\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?)(?![A-Za-z0-9])"
)
_CORRUPT_PLAIN_RUPEE_RE = re.compile(
    r"(?<![A-Za-z0-9/\\-])(?:I|\uf052)(\d{2,5}(?:\.\d{1,2})?)"
    r"(?=\s*(?:/-|only\b|towards\b|as\b|for\b|per\b|paid\b|refund\b|reimburse\b|charges?\b|compensation\b|costs?\b|expenses?\b|receipt\b|invoice\b|\)|\.|,|;|$))"
)
_FINANCIAL_CONTEXT_RE = re.compile(
    r"\b(?:paid|refund|reimburse|pay|charge|charges|price|cost|costs|compensation|"
    r"expense|expenses|receipt|invoice|total|amount|rupee|rupees|award|sum|deposit|rent|fine|fee|installation|towards)\b",
    re.IGNORECASE,
)
_PRECEDING_NON_CURRENCY_LABEL_RE = re.compile(
    r"\b(?:Form|Section|Sec\.|Article|Art\.|Rule|Exhibit|Ex\.|Schedule|Annexure|Part|Item|Code|Model|Ticket|Order|Complaint|No\.?)\s*$",
    re.IGNORECASE,
)


def normalize_currency_glyphs(text: str) -> str:
    """Repair Rupee font-CMap corruption (e.g., I18,750 / I650 -> ₹18,750 / ₹650) without altering normal words."""
    if not text:
        return text

    # Rule 1: Comma-grouped currency numbers prefixed by Latin 'I' or private-use glyph (never touches 'In', 'Section I', 'I-1')
    normalized = _CORRUPT_COMMA_RUPEE_RE.sub(lambda m: f"₹{m.group(1)}", text)

    # Rule 2: Uncomma'd 2-5 digit amounts like I650 only when line has strong financial context and no non-currency label
    if _FINANCIAL_CONTEXT_RE.search(normalized):
        def _repl_plain(match: re.Match[str]) -> str:
            prefix = normalized[max(0, match.start() - 24) : match.start()]
            if _PRECEDING_NON_CURRENCY_LABEL_RE.search(prefix):
                return match.group(0)
            return f"₹{match.group(1)}"

        normalized = _CORRUPT_PLAIN_RUPEE_RE.sub(_repl_plain, normalized)

    return normalized


def _clean_block_text(raw_text: str) -> str:
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw_text.splitlines()]
    joined = " ".join(ln for ln in lines if ln).strip()
    return normalize_currency_glyphs(joined)


def _is_standalone_heading_line(line: str) -> bool:
    stripped = line.rstrip(":").strip()
    if len(line) > 95:
        return False
    if _KNOWN_HEADING_LINE_RE.match(stripped):
        return True
    if line.isupper() and 1 <= len(line.split()) <= 12:
        return True
    if line.endswith(":") and len(line.split()) <= 8 and any(
        w in stripped.lower()
        for w in (
            "fact", "issue", "relief", "prayer", "order", "judgment", "decision",
            "reason", "argument", "submission", "law", "section", "date", "deadline",
            "part", "conclusion", "evidence", "finding", "background", "compliance",
            "hearing", "notice", "demand",
        )
    ):
        return True
    return False


def _split_block_preserving_headings(raw_text: str) -> List[str]:
    """Split a PDF block at every standalone or inline legal heading line."""
    raw_lines = [
        normalize_currency_glyphs(re.sub(r"\s+", " ", ln).strip())
        for ln in raw_text.splitlines()
        if ln.strip()
    ]
    if not raw_lines:
        return []

    segments: List[str] = []
    body_buf: List[str] = []

    def _flush_body() -> None:
        if body_buf:
            joined = normalize_currency_glyphs(" ".join(body_buf).strip())
            if joined:
                segments.extend(_split_inline_heading(joined))
            body_buf.clear()

    for line in raw_lines:
        inline_match = _INLINE_HEADING_PREFIX_RE.match(line)
        if _is_standalone_heading_line(line):
            _flush_body()
            segments.append(line)
        elif inline_match:
            _flush_body()
            segments.append(f"{inline_match.group(1).strip()}:")
            remainder = inline_match.group(2).strip()
            if remainder:
                body_buf.append(remainder)
        else:
            body_buf.append(line)

    _flush_body()
    return [normalize_currency_glyphs(s) for s in segments if s]


def _split_inline_heading(text: str) -> List[str]:
    """Split 'HEADING: body text...' into ['HEADING:', 'body text...'] cleanly."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    m = _INLINE_HEADING_PREFIX_RE.match(cleaned)
    if m:
        heading_part = f"{m.group(1).strip()}:"
        body_part = m.group(2).strip()
        if body_part:
            return [heading_part, body_part]
    return [cleaned]


def _normalize_margin_key(text: str) -> str:
    return re.sub(r"\d+", "#", text.strip().lower())


def _is_two_column_page(blocks: List[tuple], page_width: float) -> bool:
    if page_width <= 0 or len(blocks) < 4:
        return False
    mid = page_width * 0.5
    left = [b for b in blocks if float(b[2]) <= mid + page_width * 0.03]
    right = [b for b in blocks if float(b[0]) >= mid - page_width * 0.03]
    if len(left) < 2 or len(right) < 2:
        return False
    left_min_y = min(float(b[1]) for b in left)
    left_max_y = max(float(b[3]) for b in left)
    right_min_y = min(float(b[1]) for b in right)
    right_max_y = max(float(b[3]) for b in right)
    # Require substantial vertical overlap between left and right columns
    overlap = min(left_max_y, right_max_y) - max(left_min_y, right_min_y)
    return overlap > 40.0


def _sort_blocks_reading_order(blocks: List[tuple], page_width: float) -> List[tuple]:
    """Sort blocks in natural reading order, reconstructing two-column legal layouts when present."""
    if not _is_two_column_page(blocks, page_width):
        return sorted(blocks, key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)))

    mid = page_width * 0.5
    col_blocks = [
        b
        for b in blocks
        if float(b[2]) <= mid + page_width * 0.04 or float(b[0]) >= mid - page_width * 0.04
    ]
    col_top = min(float(b[1]) for b in col_blocks)
    col_bottom = max(float(b[3]) for b in col_blocks)

    top_spanning = []
    left_col = []
    right_col = []
    bottom_spanning = []

    for b in blocks:
        x0, y0, x1, y1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
        spans_center = x0 < mid - page_width * 0.04 and x1 > mid + page_width * 0.04
        if spans_center:
            if y1 <= col_top + 25.0:
                top_spanning.append(b)
            elif y0 >= col_bottom - 25.0:
                bottom_spanning.append(b)
            else:
                left_col.append(b)
        elif x1 <= mid + page_width * 0.04:
            left_col.append(b)
        else:
            right_col.append(b)

    top_spanning.sort(key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)))
    left_col.sort(key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)))
    right_col.sort(key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)))
    bottom_spanning.sort(key=lambda b: (round(float(b[1]), 1), round(float(b[0]), 1)))
    return top_spanning + left_col + right_col + bottom_spanning


def _extract_tables_as_blocks(page: pymupdf.Page) -> Tuple[List[tuple], List[Tuple[float, float, float, float]]]:
    """Detect structured tables via PyMuPDF find_tables() and return (pseudo_blocks, table_bboxes)."""
    table_blocks: List[tuple] = []
    table_bboxes: List[Tuple[float, float, float, float]] = []
    try:
        finder = page.find_tables()
        tables = getattr(finder, "tables", None) or []
    except Exception:
        return [], []

    for tbl in tables:
        try:
            bbox = tuple(float(v) for v in tbl.bbox)
            rows = tbl.extract() or []
        except Exception:
            continue
        non_empty_rows = []
        for row in rows:
            cells = [
                normalize_currency_glyphs(re.sub(r"\s+", " ", str(cell or "")).strip())
                for cell in row
            ]
            if any(cells):
                non_empty_rows.append(" | ".join(c for c in cells if c))
        if len(non_empty_rows) < 2:
            continue
        x0, y0, x1, y1 = bbox
        row_step = max(10.0, (y1 - y0) / max(1, len(non_empty_rows)))
        for idx, row_text in enumerate(non_empty_rows):
            ry0 = y0 + idx * row_step
            ry1 = min(y1, ry0 + row_step)
            table_blocks.append((x0, ry0, x1, ry1, row_text, idx, 0))
        table_bboxes.append(bbox)
    return table_blocks, table_bboxes


def _block_inside_any_table(blk: tuple, table_bboxes: List[Tuple[float, float, float, float]]) -> bool:
    if not table_bboxes:
        return False
    cx = (float(blk[0]) + float(blk[2])) * 0.5
    cy = (float(blk[1]) + float(blk[3])) * 0.5
    for tx0, ty0, tx1, ty1 in table_bboxes:
        if (tx0 - 2.0) <= cx <= (tx1 + 2.0) and (ty0 - 2.0) <= cy <= (ty1 + 2.0):
            return True
    return False


def _find_repeated_margin_keys(
    pages_raw_blocks: List[Tuple[List[tuple], float, float]]
) -> set[str]:
    """Identify running headers/footers repeated across >=3 pages inside top/bottom page margins."""
    page_count = len(pages_raw_blocks)
    if page_count < 3:
        return set()

    key_pages: Dict[str, set[int]] = {}
    for pg_idx, (blocks, _w, page_h) in enumerate(pages_raw_blocks):
        if page_h <= 0:
            continue
        for blk in blocks:
            txt = _clean_block_text(blk[4])
            if not txt or len(txt) > 95:
                continue
            y0, y1 = float(blk[1]), float(blk[3])
            in_margin = (y1 <= page_h * 0.11) or (y0 >= page_h * 0.89)
            if in_margin:
                key = _normalize_margin_key(txt)
                key_pages.setdefault(key, set()).add(pg_idx)

    min_repeat = max(3, page_count // 2)
    return {k for k, pgs in key_pages.items() if len(pgs) >= min_repeat}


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
    text_pages: List[int] = []
    ocr_pages: List[int] = []
    failed_pages: List[int] = []
    warnings: List[str] = []
    errors: List[ExtractionError] = []
    order_counter = 0

    with pymupdf.open(stream=content, filetype="pdf") as doc:
        page_count = doc.page_count
        raw_pages_data: List[Tuple[List[tuple], float, float]] = []
        for page_idx in range(page_count):
            page = doc[page_idx]
            rect = page.rect
            tbl_blocks, tbl_bboxes = _extract_tables_as_blocks(page)
            text_blocks = [
                blk
                for blk in page.get_text("blocks")
                if len(blk) >= 7
                and blk[6] == 0
                and _clean_block_text(blk[4])
                and not _block_inside_any_table(blk, tbl_bboxes)
            ]
            combined_blocks = text_blocks + tbl_blocks
            raw_pages_data.append((combined_blocks, float(rect.width), float(rect.height)))

        repeated_margins = _find_repeated_margin_keys(raw_pages_data)

        for page_idx in range(page_count):
            page_number = page_idx + 1
            page = doc[page_idx]
            raw_blocks, page_w, page_h = raw_pages_data[page_idx]

            # Filter repeated running headers/footers & standalone page numbers in margins
            filtered_blocks: List[tuple] = []
            for blk in raw_blocks:
                cleaned = _clean_block_text(blk[4])
                if not cleaned:
                    continue
                y0, y1 = float(blk[1]), float(blk[3])
                in_margin = page_h > 0 and ((y1 <= page_h * 0.11) or (y0 >= page_h * 0.89))
                if in_margin and (
                    _STANDALONE_PAGE_NUM_RE.match(cleaned)
                    or _normalize_margin_key(cleaned) in repeated_margins
                ):
                    continue
                filtered_blocks.append(blk)

            sorted_blocks = _sort_blocks_reading_order(filtered_blocks, page_w)
            digital_char_count = sum(len(_clean_block_text(blk[4])) for blk in sorted_blocks)

            if digital_char_count >= MIN_DIGITAL_CHARS_PER_PAGE:
                text_pages.append(page_number)
                local_counter = 1
                for blk in sorted_blocks:
                    segments = _split_block_preserving_headings(blk[4])
                    for seg in segments:
                        if not seg:
                            continue
                        para_id = f"p_{page_number}_{local_counter:03d}"
                        paragraphs.append(
                            ExtractedParagraph(
                                document_id=document_id,
                                page_number=page_number,
                                paragraph_id=para_id,
                                order_index=order_counter,
                                original_text=seg,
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
                        local_counter += 1
            else:
                ocr_pages.append(page_number)
                ocr_blocks, method, err = run_ocr_on_page(page, page_number=page_number, ocr_fn=ocr_fn)
                if err is not None:
                    errors.append(err)
                usable_ocr_chars = sum(len(ob.text.strip()) for ob in ocr_blocks if ob.text)
                if err is not None or usable_ocr_chars == 0:
                    failed_pages.append(page_number)
                    warnings.append(
                        f"Page {page_number} produced no readable OCR text"
                        + (f" ({err.message})" if err is not None else ".")
                    )

                local_counter = 1
                for oblk in ocr_blocks:
                    for seg in _split_block_preserving_headings(oblk.text):
                        if not seg:
                            continue
                        para_id = f"p_{page_number}_{local_counter:03d}"
                        paragraphs.append(
                            ExtractedParagraph(
                                document_id=document_id,
                                page_number=page_number,
                                paragraph_id=para_id,
                                order_index=order_counter,
                                original_text=seg,
                                bbox=oblk.bbox,
                                extraction_method=method,
                                ocr_confidence=oblk.confidence,
                            )
                        )
                        order_counter += 1
                        local_counter += 1

    has_usable_text = any(len(p.original_text.strip()) > 0 for p in paragraphs)
    if not has_usable_text and not errors:
        errors.append(
            ExtractionError(
                page_number=None,
                stage="extraction",
                message="No usable text could be extracted from the PDF document.",
            )
        )

    if ocr_pages and not failed_pages:
        warnings.append(
            f"Pages {ocr_pages} were extracted via OCR; verify exact amounts, dates, and names against the scan."
        )

    sample_text = " ".join(p.original_text for p in paragraphs[:15])
    detected_lang = detect_language(sample_text) if sample_text.strip() else "en"

    paragraphs, sections = detect_legal_structure(paragraphs)
    doc_type = classify_legal_document_type(paragraphs)

    parsed = ParsedDocument(
        document_id=document_id,
        filename=safe_name,
        page_count=page_count,
        has_usable_text=has_usable_text,
        document_type=doc_type,
        text_pages=text_pages,
        ocr_pages=ocr_pages,
        failed_pages=failed_pages,
        warnings=list(dict.fromkeys(warnings)),
        detected_language=detected_lang,
        paragraphs=paragraphs,
        sections=sections,
        errors=errors,
    )

    if extracted_json_path is not None:
        extracted_json_path.parent.mkdir(parents=True, exist_ok=True)
        extracted_json_path.write_text(parsed.model_dump_json(indent=2), encoding="utf-8")

    return parsed
