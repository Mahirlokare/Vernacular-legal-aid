"""Structure-aware legal document chunker.

Preserves paragraph boundaries, exact paragraph-to-chunk span provenance,
sentence-boundary splitting for oversized paragraphs, legal citations, dates,
and Indian court case references without arbitrary character slicing.
"""

from __future__ import annotations

import hashlib
import re
from typing import List, Set

from app.schemas.chunk import ChunkMetadata, LegalChunk, ParagraphSpan
from app.schemas.document import ExtractedParagraph, LegalSectionType, ParsedDocument

_CITATION_RE = re.compile(
    r"\b(?:Section|Sec\.|S\.|Article|Art\.|Order|Rule)\s+\d+(?:\([0-9A-Za-z]+\))*"
    r"(?:\s+(?:of|under)\s+(?:the\s+)?[A-Z][A-Za-z0-9,\s&()-]+Act,?\s*\d{4})?"
    r"|\b[A-Z][A-Za-z0-9\s,&()-]+Act,?\s*\d{4}\b",
    re.IGNORECASE,
)
_MONTH_NAMES = (
    "January|February|March|April|May|June|July|August|September|October|November|December|"
    "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
_DATE_RE = re.compile(
    rf"\b(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_NAMES})\.?\s+\d{{4}}|"
    rf"(?:{_MONTH_NAMES})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|"
    r"\d{4}-\d{2}-\d{2}|"
    r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4})\b",
    re.IGNORECASE,
)
_CASE_REF_RE = re.compile(
    r"\b(?:CC/\d+/\d+|"
    r"(?:Civil\s+Appeal|Criminal\s+Appeal|Crl\.?\s*A\.?|W\.?\s*P\.?\s*\(?[A-Za-z]*\)?|"
    r"S\.?\s*L\.?\s*P\.?\s*\(?[A-Za-z]*\)?|F\.?\s*A\.?|R\.?\s*P\.?|Suit|Execution|"
    r"Case|Complaint|Miscellaneous\s+Application|Misc\.?\s+App\.?)\s+No\.?\s*[A-Za-z0-9./\-]+(?:\s+of\s+\d{4})?|"
    r"[A-Z][A-Za-z.\s]{1,40}\s+v[s]?\.?\s+[A-Z][A-Za-z.\s]{1,40})\b"
)

_ABBREV_MASK_RE = re.compile(
    r"\b(?:Rs|Pvt|Ltd|No|Nos|Sec|Art|Mr|Mrs|Ms|Dr|vs|v|St|Co|Hon|Smt|Shri)\.",
    re.IGNORECASE,
)
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+(?=[A-Z0-9\u0900-\u0D7F])")


def _extract_legal_refs(text: str) -> tuple[List[str], List[str], List[str]]:
    citations = list(dict.fromkeys(m.group(0).strip() for m in _CITATION_RE.finditer(text)))
    dates = list(dict.fromkeys(m.group(0).strip() for m in _DATE_RE.finditer(text)))
    case_refs = list(dict.fromkeys(m.group(0).strip() for m in _CASE_REF_RE.finditer(text)))
    return citations, dates, case_refs


def _stable_chunk_id(document_id: str, section_type: LegalSectionType, para_ids: List[str], text: str) -> str:
    payload = f"{document_id}|{section_type.value}|{','.join(para_ids)}|{text}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"chk_{document_id}_{digest}"


def _split_oversized_paragraph(para: ExtractedParagraph, max_chars: int) -> List[ExtractedParagraph]:
    """Split an oversized paragraph strictly on legal sentence boundaries, preserving paragraph_id & page."""
    text = para.original_text.strip()
    if len(text) <= max_chars:
        return [para]

    masked = _ABBREV_MASK_RE.sub(lambda m: m.group(0).replace(".", "__DOT__"), text)
    sentences = [s.replace("__DOT__", ".").strip() for s in _SENT_SPLIT_RE.split(masked) if s.strip()]
    if len(sentences) <= 1:
        return [para]

    parts: List[ExtractedParagraph] = []
    cur: List[str] = []
    cur_len = 0
    for sent in sentences:
        if cur and cur_len + len(sent) + 1 > max_chars:
            parts.append(para.model_copy(update={"original_text": " ".join(cur)}))
            cur = [sent]
            cur_len = len(sent)
        else:
            cur.append(sent)
            cur_len += len(sent) + 1
    if cur:
        parts.append(para.model_copy(update={"original_text": " ".join(cur)}))
    return parts


def chunk_parsed_document(
    parsed_doc: ParsedDocument,
    document_type: str = "court_judgment",
    source_url: str = "",
    language: str = "en",
    max_chunk_chars: int = 1200,
    overlap_paragraphs: int = 1,
) -> List[LegalChunk]:
    """Group paragraphs into structure-aware, deduplicated LegalChunks with exact paragraph_spans."""
    if not parsed_doc.paragraphs:
        return []

    # Expand any single oversized paragraph along sentence boundaries while preserving provenance
    expanded_paras: List[ExtractedParagraph] = []
    for para in parsed_doc.paragraphs:
        if not para.original_text.strip():
            continue
        expanded_paras.extend(_split_oversized_paragraph(para, max_chars=max_chunk_chars))

    # Group contiguous paragraphs by (section_type, section_heading)
    section_groups: List[List[ExtractedParagraph]] = []
    for para in expanded_paras:
        if (
            not section_groups
            or section_groups[-1][0].section_type != para.section_type
            or section_groups[-1][0].section_heading != para.section_heading
        ):
            section_groups.append([para])
        else:
            section_groups[-1].append(para)

    chunks: List[LegalChunk] = []
    seen_texts: Set[str] = set()
    chunk_counter = 0

    for group in section_groups:
        sec_type = group[0].section_type
        sec_heading = group[0].section_heading
        parent_section = sec_heading or sec_type.value.replace("_", " ").title()

        idx = 0
        # Preserve multi-direction numbered final-order lists intact in one parent chunk whenever practical
        effective_max_chars = (
            max(max_chunk_chars * 3, 3600)
            if sec_type == LegalSectionType.FINAL_ORDER
            else max_chunk_chars
        )
        effective_overlap = (
            max(overlap_paragraphs, 2)
            if sec_type == LegalSectionType.FINAL_ORDER
            else overlap_paragraphs
        )
        while idx < len(group):
            window: List[ExtractedParagraph] = []
            char_len = 0

            while idx < len(group):
                candidate = group[idx]
                candidate_len = len(candidate.original_text)
                if window and (char_len + candidate_len + 1 > effective_max_chars):
                    break
                window.append(candidate)
                char_len += candidate_len + 1
                idx += 1

            combined_text = "\n".join(p.original_text for p in window).strip()
            norm_key = re.sub(r"\s+", " ", combined_text).lower()
            if combined_text and norm_key not in seen_texts:
                seen_texts.add(norm_key)
                para_ids = list(dict.fromkeys(p.paragraph_id for p in window))
                pages = sorted({p.page_number for p in window})
                spans = [
                    ParagraphSpan(
                        paragraph_id=p.paragraph_id,
                        page_number=p.page_number,
                        text=p.original_text,
                        section_type=p.section_type.value,
                    )
                    for p in window
                ]
                citations, dates, case_refs = _extract_legal_refs(combined_text)
                chunk_id = _stable_chunk_id(parsed_doc.document_id, sec_type, para_ids, combined_text)

                chunks.append(
                    LegalChunk(
                        chunk_id=chunk_id,
                        original_text=combined_text,
                        metadata=ChunkMetadata(
                            document_id=parsed_doc.document_id,
                            chunk_id=chunk_id,
                            chunk_index=chunk_counter,
                            page_numbers=pages,
                            primary_page=pages[0],
                            paragraph_ids=para_ids,
                            primary_paragraph_id=para_ids[0],
                            paragraph_spans=spans,
                            section_type=sec_type,
                            section_heading=sec_heading,
                            parent_section=parent_section,
                            document_type=document_type,
                            source_url=source_url,
                            language=language,
                            legal_citations=citations,
                            dates_mentioned=dates,
                            case_references=case_refs,
                        ),
                    )
                )
                chunk_counter += 1

            # Controlled paragraph overlap only if more paragraphs remain in this section
            if idx < len(group) and effective_overlap > 0 and len(window) > effective_overlap:
                idx -= effective_overlap

    return chunks
