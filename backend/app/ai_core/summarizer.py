"""Hierarchical long-document legal judgment summarizer (Part 8A)."""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from app.ai_core.citation_grounder import split_legal_sentences
from app.ai_core.llm_client import LLMClient, sanitize_untrusted_text
from app.ai_core.prompts import SUMMARIZATION_PROMPT
from app.processing.languages import validate_language
from app.processing.translator import translate_text
from app.schemas.citation import Citation
from app.schemas.document import LegalSectionType, ParsedDocument
from app.schemas.qa import DisclaimerBlock, StructuredSummary, SummarySection

_SECTION_SPECS = [
    ("document_identification", "1. Document Identification", [LegalSectionType.CASE_DETAILS]),
    ("facts", "2. Facts of the Case", [LegalSectionType.FACTS]),
    ("legal_issues", "3. Main Legal Issues", [LegalSectionType.ISSUES]),
    ("relevant_laws", "4. Relevant Laws and Sections", [LegalSectionType.RELEVANT_LAWS]),
    ("arguments", "5. Arguments", [LegalSectionType.ARGUMENTS]),
    ("court_reasoning", "6. Court Reasoning", [LegalSectionType.COURT_REASONING]),
    ("final_order", "7. Final Order or Decision", [LegalSectionType.FINAL_ORDER]),
    ("important_dates", "8. Important Dates", [LegalSectionType.IMPORTANT_DATES]),
]

_LAW_RE = re.compile(r"\b(?:Section\s+\d+(?:\([0-9A-Za-z]+\))?|Article\s+\d+|Consumer\s+Protection\s+Act,\s*\d{4})\b", re.IGNORECASE)
_DATE_RE = re.compile(r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b", re.IGNORECASE)
_ORDER_HINT_RE = re.compile(r"\b(?:directed\s+to|ordered|allowed|disposed|refund|compensation|pay)\b", re.IGNORECASE)


def _extractive_section_summary(paragraphs_text: List[str], max_sentences: int = 4) -> str:
    joined = "\n".join(sanitize_untrusted_text(t) for t in paragraphs_text if t.strip())
    sentences = split_legal_sentences(joined)
    if not sentences:
        return joined[:600]
    return " ".join(sentences[:max_sentences])


def summarize_parsed_document(
    parsed_doc: ParsedDocument,
    target_language: str = "en",
    llm_client: Optional[LLMClient] = None,
) -> StructuredSummary:
    """Generate a hierarchical structured summary omitting absent sections and citing exact paragraphs."""
    validate_language(target_language)
    llm = llm_client or LLMClient()

    if not parsed_doc.paragraphs:
        return StructuredSummary(
            document_id=parsed_doc.document_id,
            language=target_language,
            sections=[],
            uncertainties_and_missing_info=["No readable text was extracted from this document."],
            disclaimer=DisclaimerBlock(),
        )

    by_type: Dict[LegalSectionType, list] = {}
    for p in parsed_doc.paragraphs:
        by_type.setdefault(p.section_type, []).append(p)

    sections: List[SummarySection] = []
    missing_notes: List[str] = []
    section_summaries_for_synthesis: List[str] = []

    # Check if document is headingless (all UNKNOWN)
    only_unknown = set(by_type.keys()) == {LegalSectionType.UNKNOWN}

    if only_unknown:
        # Summarize available paragraphs faithfully without inventing section headers
        paras = by_type[LegalSectionType.UNKNOWN]
        text_summary = _extractive_section_summary([p.original_text for p in paras], max_sentences=5)
        citations = [
            Citation(
                citation_id=f"sum_cit_{idx}",
                source_document=parsed_doc.document_id,
                page_number=p.page_number,
                paragraph_id=p.paragraph_id,
                section_reference="unknown",
                original_source_text=p.original_text,
                source_type="user_document",
                relevance_score=1.0,
            )
            for idx, p in enumerate(paras[:4], start=1)
        ]
        trans = translate_text(text_summary, target_lang=target_language, source_lang="en") if target_language != "en" else None
        sections.append(
            SummarySection(
                key="document_overview",
                title="Document Overview (No Explicit Section Headings Detected)",
                content=text_summary,
                translated_content=trans.translated_text if trans else None,
                citations=citations,
            )
        )
        missing_notes.append(
            "Explicit headings (e.g., Facts, Issues, Reasoning, Final Order) were not detected in this document; content is summarized directly from available paragraphs."
        )
    else:
        for key, title, sec_types in _SECTION_SPECS:
            matched_paras = []
            for st in sec_types:
                matched_paras.extend(by_type.get(st, []))

            # Fallback inline scan ONLY for laws/dates/final_order if explicit header absent
            if not matched_paras and key == "relevant_laws":
                matched_paras = [p for p in parsed_doc.paragraphs if _LAW_RE.search(p.original_text)]
            elif not matched_paras and key == "important_dates":
                matched_paras = [p for p in parsed_doc.paragraphs if _DATE_RE.search(p.original_text)]
            elif not matched_paras and key == "final_order":
                matched_paras = [p for p in parsed_doc.paragraphs if _ORDER_HINT_RE.search(p.original_text)]

            if not matched_paras:
                missing_notes.append(f"No explicit '{title.split('. ', 1)[-1]}' section was identified in the document.")
                continue

            # Hierarchical step 1: summarize each section chunk
            raw_texts = [p.original_text for p in matched_paras]
            llm_out, _engine = llm.invoke_prompt(
                SUMMARIZATION_PROMPT,
                {
                    "section_title": title,
                    "evidence_text": "\n".join(sanitize_untrusted_text(t) for t in raw_texts[:12]),
                },
            )
            content = llm_out or _extractive_section_summary(raw_texts, max_sentences=4)
            section_summaries_for_synthesis.append(f"{title}: {content}")

            citations = [
                Citation(
                    citation_id=f"sum_{key}_{idx}",
                    source_document=parsed_doc.document_id,
                    page_number=p.page_number,
                    paragraph_id=p.paragraph_id,
                    section_reference=p.section_heading or p.section_type.value,
                    original_source_text=p.original_text,
                    source_type="user_document",
                    relevance_score=1.0,
                )
                for idx, p in enumerate(matched_paras[:4], start=1)
            ]

            translated_content = None
            if target_language != "en":
                translated_content = translate_text(content, target_lang=target_language, source_lang="en").translated_text

            sections.append(
                SummarySection(
                    key=key,
                    title=title,
                    content=content,
                    translated_content=translated_content,
                    citations=citations,
                )
            )

        # 9. Practical meaning in simple language (synthesized from final_order + important_dates)
        practical_parts = []
        order_sec = next((s for s in sections if s.key == "final_order"), None)
        dates_sec = next((s for s in sections if s.key == "important_dates"), None)
        if order_sec:
            practical_parts.append(f"Main outcome: {order_sec.content}")
        if dates_sec:
            practical_parts.append(f"Key dates mentioned: {dates_sec.content}")
        if practical_parts:
            practical_text = " ".join(practical_parts)
            practical_cits = (order_sec.citations[:2] if order_sec else []) + (dates_sec.citations[:2] if dates_sec else [])
            trans_practical = (
                translate_text(practical_text, target_lang=target_language, source_lang="en").translated_text
                if target_language != "en"
                else None
            )
            sections.append(
                SummarySection(
                    key="practical_meaning",
                    title="9. Practical Meaning in Simple Language",
                    content=practical_text,
                    translated_content=trans_practical,
                    citations=practical_cits,
                )
            )

    if parsed_doc.ocr_pages:
        missing_notes.append(
            f"Pages {parsed_doc.ocr_pages} were processed using OCR; verify exact numbers and names against the original scan."
        )

    # 10. Uncertainties or missing information section (if any notes exist)
    if missing_notes:
        uncert_text = " ".join(missing_notes)
        trans_uncert = (
            translate_text(uncert_text, target_lang=target_language, source_lang="en").translated_text
            if target_language != "en"
            else None
        )
        sections.append(
            SummarySection(
                key="uncertainties",
                title="10. Uncertainties or Missing Information",
                content=uncert_text,
                translated_content=trans_uncert,
                citations=[],
            )
        )

    return StructuredSummary(
        document_id=parsed_doc.document_id,
        language=target_language,
        sections=sections,
        uncertainties_and_missing_info=missing_notes,
        disclaimer=DisclaimerBlock(),
    )
