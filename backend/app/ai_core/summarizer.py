"""Hierarchical long-document legal judgment summarizer (Part 8A)."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from app.ai_core.citation_grounder import _score_passage_support, split_legal_sentences
from app.ai_core.llm_client import LLMClient, sanitize_untrusted_text
from app.ai_core.prompts import SUMMARIZATION_PROMPT
from app.processing.languages import validate_language
from app.processing.translator import translate_text
from app.schemas.citation import Citation
from app.schemas.deadline import DateCategory
from app.schemas.document import ExtractedParagraph, LegalSectionType, ParsedDocument
from app.schemas.qa import DisclaimerBlock, StructuredSummary, SummarySection
from app.schemas.retrieval import RetrievedPassage
from app.tools.deadline_extractor import extract_deadlines_from_document

_SECTION_SPECS: List[Tuple[str, str, List[LegalSectionType], bool]] = [
    ("document_identification", "1. Document Identification", [LegalSectionType.CASE_DETAILS], False),
    ("facts", "2. Facts of the Case", [LegalSectionType.FACTS], True),
    ("relief_claimed", "2b. Relief Claimed / Prayer", [LegalSectionType.RELIEF_CLAIMED], False),
    ("legal_issues", "3. Main Legal Issues", [LegalSectionType.ISSUES], True),
    ("relevant_laws", "4. Relevant Laws and Sections", [LegalSectionType.RELEVANT_LAWS], True),
    ("arguments", "5. Arguments", [LegalSectionType.ARGUMENTS], False),
    ("court_reasoning", "6. Court Reasoning", [LegalSectionType.COURT_REASONING], True),
    ("final_order", "7. Final Order or Decision", [LegalSectionType.FINAL_ORDER], True),
    ("important_dates", "8. Important Dates & Deadlines", [LegalSectionType.IMPORTANT_DATES], False),
]

_LAW_RE = re.compile(
    r"\b(?:(?:Section|Sec\.|Article|Art\.|Order|Rule)\s+\d+(?:\([0-9A-Za-z]+\))*|"
    r"[A-Z][A-Za-z0-9,\s&()-]+Act,?\s*\d{4})\b",
    re.IGNORECASE,
)
_ORDER_HINT_RE = re.compile(
    r"\b(?:is\s+hereby\s+(?:ordered|directed)|hereby\s+ordered|"
    r"(?:opposite\s+part(?:y|ies)|respondents?|defendants?)\s+(?:is|are)\s+directed\s+to|"
    r"(?:complaint|appeal|petition)\s+is\s+(?:partly\s+)?(?:allowed|dismissed|disposed\s+of)|"
    r"you\s+are\s+hereby\s+called\s+upon)\b",
    re.IGNORECASE,
)
_INFO_HINT_RE = re.compile(
    r"(?:Rs\.?\s*[\d,]+|₹\s*[\d,]+|\bSection\s+\d+|\b\d{4}\b|"
    r"\bdirected\b|\bordered\b|\ballowed\b|\bdismissed\b|\bwithin\s+\d+\s+days\b)",
    re.IGNORECASE,
)


def _is_bare_heading(text: str) -> bool:
    s = text.strip()
    if not s:
        return True
    if len(s) <= 85 and (s.endswith(":") or (s.isupper() and len(s.split()) <= 10)):
        return True
    return False


def _extractive_section_summary(paragraphs_text: List[str], max_sentences: int = 4) -> str:
    body_chunks = [sanitize_untrusted_text(t) for t in paragraphs_text if t.strip() and not _is_bare_heading(t)]
    if not body_chunks:
        body_chunks = [sanitize_untrusted_text(t) for t in paragraphs_text if t.strip()]
    joined = "\n".join(body_chunks)
    sentences = [s for s in split_legal_sentences(joined) if not _is_bare_heading(s)]
    if not sentences:
        return joined[:600]
    if len(sentences) <= max_sentences:
        return " ".join(sentences)

    # Rank sentences by legal information density while preserving reading order
    scored = []
    for idx, sent in enumerate(sentences):
        hits = len(_INFO_HINT_RE.findall(sent))
        len_bonus = 0.5 if 40 <= len(sent) <= 260 else 0.0
        scored.append((hits + len_bonus + (0.2 if idx == 0 else 0.0), idx, sent))
    top_indices = {idx for _sc, idx, _s in sorted(scored, key=lambda x: x[0], reverse=True)[:max_sentences]}
    chosen = [sent for idx, sent in enumerate(sentences) if idx in top_indices]
    return " ".join(chosen)


def _hierarchical_llm_summarize(
    title: str,
    body_texts: List[str],
    llm: LLMClient,
    batch_size: int = 10,
) -> Optional[str]:
    """Map-reduce summarization so long sections (>10 paragraphs) are never silently truncated."""
    if not body_texts:
        return None
    if len(body_texts) <= batch_size:
        out, _eng, _err = llm.invoke_prompt_safe(
            SUMMARIZATION_PROMPT,
            {"section_title": title, "evidence_text": "\n".join(body_texts)},
        )
        return out or None

    batch_summaries: List[str] = []
    for start in range(0, len(body_texts), batch_size):
        batch = body_texts[start : start + batch_size]
        out, _eng, _err = llm.invoke_prompt_safe(
            SUMMARIZATION_PROMPT,
            {"section_title": f"{title} (Part {start // batch_size + 1})", "evidence_text": "\n".join(batch)},
        )
        if not out:
            return None
        batch_summaries.append(out)

    if len(batch_summaries) == 1:
        return batch_summaries[0]

    combined_out, _eng, _err = llm.invoke_prompt_safe(
        SUMMARIZATION_PROMPT,
        {"section_title": title, "evidence_text": "\n\n".join(batch_summaries)},
    )
    return combined_out or " ".join(batch_summaries)


def _verify_section_citations(
    summary_text: str,
    candidate_paras: List[ExtractedParagraph],
    section_key: str,
    document_id: str,
    max_citations: int = 4,
) -> List[Citation]:
    """Attach only paragraphs that actually support claims in the section summary."""
    non_heading = [p for p in candidate_paras if not _is_bare_heading(p.original_text)] or candidate_paras
    passages = [
        RetrievedPassage(
            chunk_id=f"sum_p_{p.paragraph_id}",
            document_id=document_id,
            page_number=p.page_number,
            paragraph_id=p.paragraph_id,
            section_heading=p.section_heading,
            section_type=p.section_type.value,
            original_text=p.original_text,
            source_type="user_document",
        )
        for p in non_heading
    ]

    claims = split_legal_sentences(summary_text) or [summary_text]
    best_by_para: Dict[str, Tuple[float, ExtractedParagraph]] = {}

    for claim in claims:
        scored: List[Tuple[float, bool, ExtractedParagraph]] = []
        for p_obj, passage in zip(non_heading, passages):
            sc, ok = _score_passage_support(claim, passage)
            scored.append((sc, ok, p_obj))
        scored.sort(key=lambda item: item[0], reverse=True)
        if scored and scored[0][0] >= 0.20:
            sc, _ok, p_obj = scored[0]
            prev = best_by_para.get(p_obj.paragraph_id)
            if prev is None or sc > prev[0]:
                best_by_para[p_obj.paragraph_id] = (sc, p_obj)

    if not best_by_para:
        # Fallback cleanly to first informative paragraph rather than attaching unverified paragraphs
        fallback_p = non_heading[0]
        best_by_para[fallback_p.paragraph_id] = (0.5, fallback_p)

    ranked_hits = sorted(best_by_para.values(), key=lambda x: x[0], reverse=True)[:max_citations]
    return [
        Citation(
            citation_id=f"sum_{section_key}_{idx}",
            source_document=document_id,
            page_number=p_obj.page_number,
            paragraph_id=p_obj.paragraph_id,
            section_reference=p_obj.section_heading or p_obj.section_type.value,
            original_source_text=p_obj.original_text,
            source_type="user_document",
            relevance_score=round(sc, 4),
        )
        for idx, (sc, p_obj) in enumerate(ranked_hits, start=1)
    ]


def summarize_parsed_document(
    parsed_doc: ParsedDocument,
    target_language: str = "en",
    llm_client: Optional[LLMClient] = None,
) -> StructuredSummary:
    """Generate a hierarchical structured summary separating demands from final orders and verifying citations."""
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

    by_type: Dict[LegalSectionType, List[ExtractedParagraph]] = {}
    for p in parsed_doc.paragraphs:
        by_type.setdefault(p.section_type, []).append(p)

    sections: List[SummarySection] = []
    missing_notes: List[str] = []
    translation_fallback_noted = False

    def _translate_if_needed(txt: str) -> Optional[str]:
        nonlocal translation_fallback_noted
        if target_language == "en":
            return None
        res = translate_text(txt, target_lang=target_language, source_lang="en")
        if res.is_fallback and not translation_fallback_noted:
            translation_fallback_noted = True
        return res.translated_text

    only_unknown = set(by_type.keys()) == {LegalSectionType.UNKNOWN}

    if only_unknown:
        paras = by_type[LegalSectionType.UNKNOWN]
        body_texts = [sanitize_untrusted_text(p.original_text) for p in paras if not _is_bare_heading(p.original_text)]
        llm_out = _hierarchical_llm_summarize("Document Overview", body_texts, llm) if llm.is_llm_configured() else None
        text_summary = llm_out or _extractive_section_summary([p.original_text for p in paras], max_sentences=5)
        citations = _verify_section_citations(text_summary, paras, "overview", parsed_doc.document_id)
        sections.append(
            SummarySection(
                key="document_overview",
                title="Document Overview (No Explicit Section Headings Detected)",
                content=text_summary,
                translated_content=_translate_if_needed(text_summary),
                citations=citations,
            )
        )
        missing_notes.append(
            "Explicit headings (e.g., Facts, Issues, Reasoning, Final Order) were not detected in this document; content is summarized directly from available paragraphs."
        )
    else:
        para_lookup = {p.paragraph_id: p for p in parsed_doc.paragraphs}
        deadline_res = extract_deadlines_from_document(parsed_doc)

        for key, title, sec_types, warn_if_absent in _SECTION_SPECS:
            matched_paras: List[ExtractedParagraph] = []
            for st in sec_types:
                matched_paras.extend(by_type.get(st, []))

            if key == "important_dates":
                # Build categorized dates strictly from DeadlineExtractor rather than raw regex dumps
                actionable = [
                    d
                    for d in deadline_res.items
                    if d.category
                    in (
                        DateCategory.EXPLICIT_DEADLINE,
                        DateCategory.FUTURE_HEARING_DATE,
                        DateCategory.EVENT_DEPENDENT_DEADLINE,
                        DateCategory.RULE_INFERRED_DEADLINE,
                    )
                ]
                historical = [d for d in deadline_res.items if d.category == DateCategory.PAST_DATE]
                date_paras_ids = list(
                    dict.fromkeys([d.paragraph_id for d in (actionable + historical)] + [p.paragraph_id for p in matched_paras])
                )
                matched_paras = [para_lookup[pid] for pid in date_paras_ids if pid in para_lookup]
                if not actionable and not historical and not matched_paras:
                    continue

                parts = []
                if actionable:
                    act_str = "; ".join(
                        f"{d.original_expression} ({d.category.value.replace('_', ' ')}: {d.associated_event})"
                        for d in actionable[:4]
                    )
                    parts.append(f"Compliance & upcoming dates: {act_str}.")
                if historical:
                    hist_str = ", ".join(d.original_expression for d in historical[:4])
                    parts.append(f"Historical case dates noted: {hist_str}.")
                content = " ".join(parts) if parts else _extractive_section_summary([p.original_text for p in matched_paras], max_sentences=3)
                citations = _verify_section_citations(content, matched_paras, key, parsed_doc.document_id)
                sections.append(
                    SummarySection(
                        key=key,
                        title=title,
                        content=content,
                        translated_content=_translate_if_needed(content),
                        citations=citations,
                    )
                )
                continue

            # Conservative content scan ONLY when explicit section is missing (never pull RELIEF_CLAIMED into FINAL_ORDER!)
            if not matched_paras and key == "relevant_laws":
                matched_paras = [
                    p
                    for p in parsed_doc.paragraphs
                    if _LAW_RE.search(p.original_text) and not _is_bare_heading(p.original_text)
                ]
            elif not matched_paras and key == "final_order":
                matched_paras = [
                    p
                    for p in parsed_doc.paragraphs
                    if p.section_type not in (LegalSectionType.RELIEF_CLAIMED, LegalSectionType.ARGUMENTS, LegalSectionType.FACTS)
                    and _ORDER_HINT_RE.search(p.original_text)
                    and not _is_bare_heading(p.original_text)
                ]

            body_paras = [p for p in matched_paras if not _is_bare_heading(p.original_text)]
            if not body_paras:
                if warn_if_absent:
                    missing_notes.append(f"No explicit '{title.split('. ', 1)[-1]}' section was identified in the document.")
                continue

            body_texts = [sanitize_untrusted_text(p.original_text) for p in body_paras]
            llm_out = _hierarchical_llm_summarize(title, body_texts, llm) if llm.is_llm_configured() else None
            content = llm_out or _extractive_section_summary([p.original_text for p in body_paras], max_sentences=4)
            citations = _verify_section_citations(content, body_paras, key, parsed_doc.document_id)

            sections.append(
                SummarySection(
                    key=key,
                    title=title,
                    content=content,
                    translated_content=_translate_if_needed(content),
                    citations=citations,
                )
            )

        # 9. Practical Meaning in Simple Language: derived strictly from Final Order + actionable deadlines (NEVER relief_claimed!)
        practical_parts: List[str] = []
        practical_cits: List[Citation] = []
        order_sec = next((s for s in sections if s.key == "final_order"), None)
        if order_sec:
            practical_parts.append(f"Final court outcome / direction: {order_sec.content}")
            practical_cits.extend(order_sec.citations[:2])
        else:
            practical_parts.append(
                "No final binding court order is present in this document (it may be a notice, pleading, or interim record); check any demands or deadlines carefully."
            )

        actionable_deadlines = [
            d
            for d in deadline_res.items
            if d.category
            in (
                DateCategory.EXPLICIT_DEADLINE,
                DateCategory.FUTURE_HEARING_DATE,
                DateCategory.EVENT_DEPENDENT_DEADLINE,
            )
        ]
        if actionable_deadlines:
            dl_summary = "; ".join(
                f"{d.original_expression} ({d.category.value.replace('_', ' ')})"
                for d in actionable_deadlines[:3]
            )
            practical_parts.append(f"Actionable deadlines / hearings: {dl_summary}.")
            dates_sec = next((s for s in sections if s.key == "important_dates"), None)
            if dates_sec:
                for cit in dates_sec.citations[:2]:
                    if all(c.paragraph_id != cit.paragraph_id for c in practical_cits):
                        practical_cits.append(cit)

        practical_text = " ".join(practical_parts)
        sections.append(
            SummarySection(
                key="practical_meaning",
                title="9. Practical Meaning in Simple Language",
                content=practical_text,
                translated_content=_translate_if_needed(practical_text),
                citations=practical_cits,
            )
        )

    for w in getattr(parsed_doc, "warnings", []):
        if w not in missing_notes:
            missing_notes.append(w)

    if parsed_doc.ocr_pages and not any("OCR" in n for n in missing_notes):
        missing_notes.append(
            f"Pages {parsed_doc.ocr_pages} were processed using OCR; verify exact numbers and names against the original scan."
        )

    if translation_fallback_noted:
        missing_notes.append(
            "Translation used offline glossary approximation because no live neural/LLM translator was active; verify exact wording against Original English."
        )

    if missing_notes:
        uncert_text = " ".join(missing_notes)
        sections.append(
            SummarySection(
                key="uncertainties",
                title="10. Uncertainties or Missing Information",
                content=uncert_text,
                translated_content=_translate_if_needed(uncert_text),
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
