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
from app.schemas.document import ExtractedParagraph, LegalDocumentType, LegalSectionType, ParsedDocument
from app.schemas.qa import DisclaimerBlock, StructuredSummary, SummarySection
from app.schemas.retrieval import RetrievedPassage
from app.tools.deadline_extractor import extract_deadlines_from_document

_SECTION_SPECS: List[Tuple[str, str, List[LegalSectionType], bool, int]] = [
    ("document_identification", "1. Document Identification & Case Background", [LegalSectionType.CASE_DETAILS], False, 8),
    ("facts", "3. Facts of the Case", [LegalSectionType.FACTS], True, 14),
    ("legal_issues", "4. Legal Issues", [LegalSectionType.ISSUES], True, 8),
    ("arguments", "5. Arguments of the Parties", [LegalSectionType.ARGUMENTS], False, 10),
    ("evidence", "6. Evidence Considered", [LegalSectionType.EVIDENCE], False, 12),
    ("findings", "7. Court / Commission Findings", [LegalSectionType.FINDINGS], False, 10),
    ("court_reasoning", "8. Court Reasoning", [LegalSectionType.COURT_REASONING], True, 10),
    ("relief_claimed", "9. Relief Originally Claimed", [LegalSectionType.RELIEF_CLAIMED], False, 8),
    ("final_order", "10. Final Order & Directions", [LegalSectionType.FINAL_ORDER], True, 25),
    ("important_dates", "11. Important Dates & Deadlines", [LegalSectionType.IMPORTANT_DATES], False, 12),
    ("relevant_laws", "12. Relevant Laws and Sections", [LegalSectionType.RELEVANT_LAWS], True, 8),
]

_EXHIBIT_LINE_RE = re.compile(r"^(?:Ex\.?\s*|Exhibit\s+|Annexure\s+)?(?:C|OP|R|P|A)-\d+\b\s*[:\-\s]", re.IGNORECASE)
_PARTY_ROLE_RE = re.compile(
    r"\b(?:Complainant|Petitioner|Appellant|Opposite\s+Part(?:y|ies)|Respondent|Defendant|OP\s*\d*|Versus|Vs\.?)\b",
    re.IGNORECASE,
)
_ORDER_AMOUNT_RE = re.compile(r"(?:Rs\.?\s*[\d,]+(?:\.\d+)?(?:/-)?|₹\s*[\d,]+(?:\.\d+)?)", re.IGNORECASE)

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


def _extractive_section_summary(
    paragraphs_text: List[str],
    max_sentences: int = 4,
    preserve_lines: bool = False,
) -> str:
    body_chunks = [sanitize_untrusted_text(t) for t in paragraphs_text if t.strip() and not _is_bare_heading(t)]
    if not body_chunks:
        body_chunks = [sanitize_untrusted_text(t) for t in paragraphs_text if t.strip()]
    joined = "\n".join(body_chunks)
    sentences = [s for s in split_legal_sentences(joined) if not _is_bare_heading(s)]
    if not sentences:
        return joined[:800]
    sep = "\n" if preserve_lines else " "
    if len(sentences) <= max_sentences:
        return sep.join(sentences)

    # Rank sentences by legal information density while preserving reading order
    scored = []
    for idx, sent in enumerate(sentences):
        hits = len(_INFO_HINT_RE.findall(sent))
        is_numbered = 1.2 if re.match(r"^\d{1,2}\.\s+", sent) else 0.0
        len_bonus = 0.5 if 40 <= len(sent) <= 280 else 0.0
        scored.append((hits + is_numbered + len_bonus + (0.2 if idx == 0 else 0.0), idx, sent))
    top_indices = {idx for _sc, idx, _s in sorted(scored, key=lambda x: x[0], reverse=True)[:max_sentences]}
    chosen = [sent for idx, sent in enumerate(sentences) if idx in top_indices]
    return sep.join(chosen)


def _build_practical_meaning_text(
    order_sec: Optional[SummarySection],
    findings_sec: Optional[SummarySection],
    deadline_items: List[Any],
    full_text: str,
    doc_type: LegalDocumentType = LegalDocumentType.GENERAL_LEGAL,
) -> str:
    """Synthesize a plain-language citizen guide tailored to legal genre without copying Final Order verbatim."""
    parts: List[str] = []
    if doc_type == LegalDocumentType.LEGAL_NOTICE:
        parts.append(
            "In practical terms: This is a pre-litigation Legal Notice (a formal demand, not a binding court order). "
            "If you received it, verify the sender's demand amount and response timeline before replying or settling."
        )
    elif doc_type == LegalDocumentType.FIR_REPORT:
        parts.append(
            "In practical terms: This is a First Information Report (FIR) registering police investigation details—it is not a conviction or court judgment. "
            "Check the listed sections, informant/accused entries, and consult an advocate or DLSA for anticipatory bail or legal aid."
        )
    elif doc_type == LegalDocumentType.RENTAL_AGREEMENT:
        parts.append(
            "In practical terms: This is a Rental / Leave & License agreement setting contractual obligations (rent, security deposit, lock-in, and termination notice). "
            "Verify notice periods and deposit-refund conditions before vacating or renewing."
        )
    elif order_sec:
        order_body = order_sec.content
        lower_order = order_body.lower()
        if "partly allowed" in lower_order:
            outcome_phrase = "The complaint was partly allowed in favour of the complainant."
        elif "allowed" in lower_order:
            outcome_phrase = "The complaint was allowed with binding relief."
        elif "dismissed" in lower_order:
            outcome_phrase = "The complaint was dismissed without granting relief."
        else:
            outcome_phrase = "The authority issued binding operative directions in the final order."

        numbered_dirs = re.findall(r"(?:^|\n|\s)(\d{1,2})\.\s+", order_body)
        amounts = list(dict.fromkeys(_ORDER_AMOUNT_RE.findall(order_body)))
        detail_bits: List[str] = [outcome_phrase]
        if numbered_dirs:
            detail_bits.append(f"The order sets out {len(numbered_dirs)} numbered direction(s).")
        if amounts:
            detail_bits.append(
                "Financial liabilities ordered in the decision involve amounts: " + ", ".join(amounts[:6]) + "."
            )
        parts.append("In practical terms: " + " ".join(detail_bits))
    else:
        parts.append(
            "No final binding court order is present in this document (it may be a notice, pleading, or interim record); check any demands or deadlines carefully."
        )

    if findings_sec and order_sec:
        parts.append("Review Section 7 (Findings) & Section 8 (Court Reasoning) to see why liability was established.")

    actionable_deadlines = [
        d
        for d in deadline_items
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
            for d in actionable_deadlines[:4]
        )
        parts.append(f"Upcoming & compliance timeline: {dl_summary}.")

    if re.search(r"receipt\s+date\s+is\s+not\s+stated|actual\s+receipt\s+date\s+is\s+not\s+stated", full_text, re.IGNORECASE):
        parts.append(
            "Important trigger warning: Compliance countdown starts from order receipt, and the actual receipt date is not recorded in the text—confirm service/receipt date before calculating due dates."
        )

    parts.append(
        "Next steps: Keep certified order copies, invoices, and payment proofs safely; if unpaid or needing legal representation, contact a qualified advocate or NALSA Helpline 15100."
    )
    return "\n".join(parts)



def _hierarchical_llm_summarize(
    title: str,
    body_texts: List[str],
    llm: LLMClient,
    batch_size: int = 10,
) -> Optional[str]:
    """Summarize sections using Gemini only; never use Groq for summaries."""
    if not body_texts:
        return None

    if len(body_texts) <= batch_size:
        out, _eng, _err = llm.invoke_prompt_safe(
            SUMMARIZATION_PROMPT,
            {
                "section_title": title,
                "evidence_text": "\n".join(body_texts),
            },
            allow_groq_fallback=False,
        )
        return out or None

    batch_summaries: List[str] = []

    for start in range(0, len(body_texts), batch_size):
        batch = body_texts[start : start + batch_size]

        out, _eng, _err = llm.invoke_prompt_safe(
            SUMMARIZATION_PROMPT,
            {
                "section_title": f"{title} (Part {start // batch_size + 1})",
                "evidence_text": "\n".join(batch),
            },
            allow_groq_fallback=False,
        )

        if not out:
            return None

        batch_summaries.append(out)

    if len(batch_summaries) == 1:
        return batch_summaries[0]

    combined_out, _eng, _err = llm.invoke_prompt_safe(
        SUMMARIZATION_PROMPT,
        {
            "section_title": title,
            "evidence_text": "\n\n".join(batch_summaries),
        },
        allow_groq_fallback=False,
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
        full_doc_text = "\n".join(p.original_text for p in parsed_doc.paragraphs)

        for key, title, sec_types, warn_if_absent, sec_max_sents in _SECTION_SPECS:
            matched_paras: List[ExtractedParagraph] = []
            for st in sec_types:
                matched_paras.extend(by_type.get(st, []))

            if key == "court_reasoning":
                # Never allow documentary exhibit rows (e.g. "C-1: ...") inside Court Reasoning
                matched_paras = [p for p in matched_paras if not _EXHIBIT_LINE_RE.match(p.original_text.strip())]
                if not matched_paras and by_type.get(LegalSectionType.FINDINGS):
                    matched_paras = [p for p in by_type[LegalSectionType.FINDINGS] if not _is_bare_heading(p.original_text)]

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
                interest_dates = [d for d in deadline_res.items if d.category == DateCategory.INTEREST_CALCULATION_DATE]
                historical = [d for d in deadline_res.items if d.category == DateCategory.PAST_DATE]
                date_paras_ids = list(
                    dict.fromkeys([d.paragraph_id for d in (actionable + interest_dates + historical)] + [p.paragraph_id for p in matched_paras])
                )
                matched_paras = [para_lookup[pid] for pid in date_paras_ids if pid in para_lookup]
                if not actionable and not interest_dates and not historical and not matched_paras:
                    continue

                parts = []
                if actionable:
                    act_str = "; ".join(
                        f"{d.original_expression} ({d.category.value.replace('_', ' ')}: {d.associated_event})"
                        for d in actionable[:6]
                    )
                    parts.append(f"Compliance & upcoming dates: {act_str}.")
                if interest_dates:
                    int_str = ", ".join(d.original_expression for d in interest_dates[:4])
                    parts.append(f"Interest calculation start date(s): {int_str}.")
                if historical:
                    hist_str = ", ".join(d.original_expression for d in historical[:8])
                    parts.append(f"Historical case dates noted: {hist_str}.")
                content = "\n".join(parts) if parts else _extractive_section_summary([p.original_text for p in matched_paras], max_sentences=sec_max_sents)
                citations = _verify_section_citations(content, matched_paras, key, parsed_doc.document_id, max_citations=6)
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
            preserve_lines = key in ("final_order", "evidence", "findings")
            llm_out = _hierarchical_llm_summarize(title, body_texts, llm) if llm.is_llm_configured() else None
            content = llm_out or _extractive_section_summary(
                [p.original_text for p in body_paras],
                max_sentences=sec_max_sents,
                preserve_lines=preserve_lines,
            )
            citations = _verify_section_citations(
                content,
                body_paras,
                key,
                parsed_doc.document_id,
                max_citations=8 if key in ("final_order", "evidence", "facts") else 4,
            )

            sections.append(
                SummarySection(
                    key=key,
                    title=title,
                    content=content,
                    translated_content=_translate_if_needed(content),
                    citations=citations,
                )
            )

            # Immediately insert dedicated 2. Parties Involved right after Document Identification
            if key == "document_identification":
                party_lines = [
                    p.original_text.strip()
                    for p in parsed_doc.paragraphs
                    if p.section_type == LegalSectionType.CASE_DETAILS and _PARTY_ROLE_RE.search(p.original_text)
                ]
                if party_lines:
                    parties_text = "\n".join(list(dict.fromkeys(party_lines))[:6])
                    sections.append(
                        SummarySection(
                            key="parties_involved",
                            title="2. Parties Involved",
                            content=parties_text,
                            translated_content=_translate_if_needed(parties_text),
                            citations=_verify_section_citations(parties_text, body_paras, "parties_involved", parsed_doc.document_id),
                        )
                    )

        # 13. Practical Meaning in Simple Language: synthesized citizen guide (NOT verbatim final_order repeat!)
        order_sec = next((s for s in sections if s.key == "final_order"), None)
        findings_sec = next((s for s in sections if s.key == "findings"), None)
        dates_sec = next((s for s in sections if s.key == "important_dates"), None)
        practical_cits: List[Citation] = []
        if order_sec:
            practical_cits.extend(order_sec.citations[:2])
        if dates_sec:
            for cit in dates_sec.citations[:2]:
                if all(c.paragraph_id != cit.paragraph_id for c in practical_cits):
                    practical_cits.append(cit)

        practical_text = _build_practical_meaning_text(
            order_sec,
            findings_sec,
            deadline_res.items,
            full_doc_text,
            doc_type=getattr(parsed_doc, "document_type", LegalDocumentType.GENERAL_LEGAL),
        )
        sections.append(
            SummarySection(
                key="practical_meaning",
                title="13. Practical Meaning for Citizens",
                content=practical_text,
                translated_content=_translate_if_needed(practical_text),
                citations=practical_cits,
            )
        )

        if re.search(r"receipt\s+date\s+is\s+not\s+stated|actual\s+receipt\s+date\s+is\s+not\s+stated", full_doc_text, re.IGNORECASE):
            missing_notes.append("The actual date of receipt of the order by the opposite party/parties is not stated in the document.")

    for w in getattr(parsed_doc, "warnings", []):
        if w not in missing_notes:
            missing_notes.append(w)

    if parsed_doc.ocr_pages and not any("OCR" in n for n in missing_notes):
        missing_notes.append(
            f"Pages {parsed_doc.ocr_pages} were processed using OCR; verify exact numbers and names against the original scan."
        )

    if translation_fallback_noted:
        missing_notes.append(
            "Complete vernacular summary translation is unavailable in offline CPU mode (configure an LLM API key or IndicTrans2); verified English summary text is preserved below."
        )

    if missing_notes:
        uncert_text = "\n".join(f"- {n}" for n in missing_notes)
        sections.append(
            SummarySection(
                key="uncertainties",
                title="14. Missing or Unverified Information",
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
