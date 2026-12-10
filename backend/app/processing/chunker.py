"""Structure-aware legal document chunker.

Preserves paragraph boundaries, section headings, page numbers, hierarchy,
legal citations, dates, and case references without arbitrary character slicing.
"""

from __future__ import annotations

import hashlib
import re
from typing import List, Set

from app.schemas.chunk import ChunkMetadata, LegalChunk
from app.schemas.document import ExtractedParagraph, LegalSectionType, ParsedDocument

_CITATION_RE = re.compile(
    r"\b(?:Section|Sec\.|S\.|Article|Art\.|Order|Rule)\s+\d+(?:\([0-9A-Za-z]+\))?(?:\s+of\s+(?:the\s+)?[A-Z][A-Za-z0-9,\s]+Act,?\s*\d{4})?",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"\b(?:\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b",
    re.IGNORECASE,
)
_CASE_REF_RE = re.compile(
    r"\b(?:CC/\d+/\d+|Case\s+No\.?\s*[A-Za-z0-9/\-]+|Complaint\s+No\.?\s*[A-Za-z0-9/\-]+|Miscellaneous\s+Application\s+No\.?\s*\d+\s+of\s+\d{4}|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+v[s]?\.?\s+[A-Z][A-Za-z.\s]+)\b"
)


def _extract_legal_refs(text: str) -> tuple[List[str], List[str], List[str]]:
    citations = list(dict.fromkeys(m.group(0).strip() for m in _CITATION_RE.finditer(text)))
    dates = list(dict.fromkeys(m.group(0).strip() for m in _DATE_RE.finditer(text)))
    case_refs = list(dict.fromkeys(m.group(0).strip() for m in _CASE_REF_RE.finditer(text)))
    return citations, dates, case_refs


def _stable_chunk_id(document_id: str, section_type: LegalSectionType, para_ids: List[str], text: str) -> str:
    payload = f"{document_id}|{section_type.value}|{','.join(para_ids)}|{text}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"chk_{document_id}_{digest}"


def chunk_parsed_document(
    parsed_doc: ParsedDocument,
    document_type: str = "court_judgment",
    source_url: str = "",
    language: str = "en",
    max_chunk_chars: int = 1200,
    overlap_paragraphs: int = 1,
) -> List[LegalChunk]:
    """Group paragraphs into structure-aware, deduplicated LegalChunks."""
    if not parsed_doc.paragraphs:
        return []

    # Group contiguous paragraphs by (section_type, section_heading)
    section_groups: List[List[ExtractedParagraph]] = []
    for para in parsed_doc.paragraphs:
        if not para.original_text.strip():
            continue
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
        while idx < len(group):
            window: List[ExtractedParagraph] = []
            char_len = 0

            while idx < len(group):
                candidate = group[idx]
                candidate_len = len(candidate.original_text)
                if window and (char_len + candidate_len + 1 > max_chunk_chars):
                    break
                window.append(candidate)
                char_len += candidate_len + 1
                idx += 1

            combined_text = "\n".join(p.original_text for p in window).strip()
            norm_key = re.sub(r"\s+", " ", combined_text).lower()
            if combined_text and norm_key not in seen_texts:
                seen_texts.add(norm_key)
                para_ids = [p.paragraph_id for p in window]
                pages = sorted({p.page_number for p in window})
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
            if idx < len(group) and overlap_paragraphs > 0 and len(window) > overlap_paragraphs:
                idx -= overlap_paragraphs

    return chunks
