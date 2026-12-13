"""Rule + heading-based legal-document structure detector.

Separates complainant's requested relief (RELIEF_CLAIMED) from the court's
binding decision (FINAL_ORDER), preserves section-specific confidence scores,
and marks unrecognizable blocks as `unknown` rather than inventing sections.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from app.schemas.document import DetectedSection, ExtractedParagraph, LegalDocumentType, LegalSectionType

_OPT_NUM = r"(?:(?:section\s+)?[0-9IVX]+[\.\)]\s+)?"

_HEADING_PATTERNS: List[Tuple[LegalSectionType, re.Pattern[str], float]] = [
    (
        LegalSectionType.CASE_DETAILS,
        re.compile(
            rf"^{_OPT_NUM}(?:in\s+the\s+(?:supreme|high|district|civil|consumer|national|state)|"
            r"before\s+the|case\s+(?:no|details)|complaint\s+no|miscellaneous\s+application|"
            r"civil\s+appeal\s+no|writ\s+petition|cause\s+title|memo\s+of\s+parties|"
            r"first\s+information\s+report|f\.?i\.?r\.?\s+no|police\s+station|"
            r"legal\s+notice|noticee|informant|details\s+of\s+accused|"
            r"leave\s+and\s+license|rent\s+agreement|lease\s+deed|"
            r"landlord|licensor|lessor|tenant|licensee|lessee|schedule\s+of\s+property|"
            r"between|versus|vs\.?|parties|coram|subject|re)\b[:\-]?",
            re.IGNORECASE,
        ),
        0.92,
    ),
    (
        LegalSectionType.FACTS,
        re.compile(
            rf"^{_OPT_NUM}(?:(?:brief\s+)?facts(?:\s+of\s+the\s+case)?|background(?:\s+and\s+facts)?|case\s+background|"
            r"factual\s+(?:matrix|background)|particulars\s+of\s+(?:the\s+)?dispute|"
            r"occurrence\s+of\s+offence|brief\s+contents\s+of\s+(?:f\.?i\.?r\.?|complaint)|"
            r"under\s+instructions|terms\s+and\s+conditions|monthly\s+rent|license\s+fee|security\s+deposit|"
            r"case\s+of\s+the\s+(?:complainant|petitioner|appellant|plaintiff))\b[:\-]?",
            re.IGNORECASE,
        ),
        0.95,
    ),
    (
        LegalSectionType.ISSUES,
        re.compile(
            rf"^{_OPT_NUM}(?:(?:legal\s+)?issues?(?:\s+(?:framed|for\s+(?:consideration|determination)))?|"
            r"points?\s+for\s+(?:determination|consideration)|questions?\s+for\s+consideration)\b[:\-]?",
            re.IGNORECASE,
        ),
        0.95,
    ),
    (
        LegalSectionType.RELIEF_CLAIMED,
        re.compile(
            rf"^{_OPT_NUM}(?:reliefs?(?:\s+originally)?\s+claimed|reliefs?\s+sought|relief\s+prayed|prayers?|"
            r"claim\s+of\s+the\s+(?:complainant|petitioner|plaintiff))\b[:\-]?",
            re.IGNORECASE,
        ),
        0.95,
    ),
    (
        LegalSectionType.ARGUMENTS,
        re.compile(
            rf"^{_OPT_NUM}(?:arguments?(?:\s+of\s+(?:the\s+)?parties)?|submissions?|contentions?|"
            r"(?:case|response|reply|written\s+(?:version|statement)|defence)\s+of\s+"
            r"(?:the\s+)?(?:opposite\s+part(?:y|ies)|respondents?|defendants?))\b[:\-]?",
            re.IGNORECASE,
        ),
        0.93,
    ),
    (
        LegalSectionType.EVIDENCE,
        re.compile(
            rf"^{_OPT_NUM}(?:evidence(?:\s+considered|\s+on\s+record|\s+produced)?|"
            r"documentary\s+evidence|exhibits?(?:\s+considered)?|list\s+of\s+exhibits?)\b[:\-]?",
            re.IGNORECASE,
        ),
        0.94,
    ),
    (
        LegalSectionType.FINDINGS,
        re.compile(
            rf"^{_OPT_NUM}(?:(?:court|commission(?:'s)?|tribunal(?:'s)?)\s+findings?|"
            r"findings?(?:\s+and\s+observations?)?|observations?\s+and\s+findings?)\b[:\-]?",
            re.IGNORECASE,
        ),
        0.94,
    ),
    (
        LegalSectionType.RELEVANT_LAWS,
        re.compile(
            rf"^{_OPT_NUM}(?:relevant\s+laws?(?:\s+and\s+sections?)?|statutory\s+provisions?|"
            r"act\s+and\s+sections?|applicable\s+laws?|legal\s+framework|provisions\s+considered)\b[:\-]?",
            re.IGNORECASE,
        ),
        0.93,
    ),
    (
        LegalSectionType.COURT_REASONING,
        re.compile(
            rf"^{_OPT_NUM}(?:court\s+reasoning|reasons?|reasoning|analysis|discussion|ratio\s+decidendi|"
            r"evaluation\s+of\s+evidence|consideration(?:\s+and\s+reasoning)?|observations?)\b[:\-]?",
            re.IGNORECASE,
        ),
        0.93,
    ),
    (
        LegalSectionType.IMPORTANT_DATES,
        re.compile(
            rf"^{_OPT_NUM}(?:important\s+dates?(?:\s+and\s+compliance)?|deadlines?|lock-?in\s+period|"
            r"termination(?:\s+and\s+notice)?(?:\s+period)?|notice\s+period|action\s+taken|"
            r"compliance\s+(?:period|schedule|timeline)|next\s+(?:date\s+of\s+hearing|listing))\b[:\-]?",
            re.IGNORECASE,
        ),
        0.94,
    ),
    (
        LegalSectionType.FINAL_ORDER,
        re.compile(
            rf"^{_OPT_NUM}(?:final\s+order|operative\s+(?:order|part|portion)|"
            r"order(?:\s+and\s+judgment)?|judgment|decision|disposition|"
            r"conclusion(?:\s+and\s+order)?|directions?|result|held|demand\s+and\s+timeline|take\s+notice)\b[:\-]?",
            re.IGNORECASE,
        ),
        0.95,
    ),
]

_CONTENT_HINTS: List[Tuple[LegalSectionType, re.Pattern[str], float]] = [
    (
        LegalSectionType.FINAL_ORDER,
        re.compile(
            r"\b(?:is\s+hereby\s+(?:ordered|directed)|hereby\s+ordered|opposite\s+part(?:y|ies)\s+(?:is|are)\s+directed\s+to|"
            r"respondent\s+(?:is|are)\s+directed\s+to|complaint\s+is\s+(?:partly\s+)?(?:allowed|dismissed)|"
            r"appeal\s+is\s+(?:allowed|dismissed|disposed)|petition\s+is\s+(?:allowed|dismissed|disposed\s+of)|"
            r"you\s+are\s+hereby\s+called\s+upon)\b",
            re.IGNORECASE,
        ),
        0.74,
    ),
    (
        LegalSectionType.RELIEF_CLAIMED,
        re.compile(
            r"\b(?:complainant\s+(?:prays|seeks|has\s+prayed|claimed|claims)|"
            r"petitioner\s+(?:prays|seeks)|reliefs?\s+(?:sought|prayed\s+for)\s+(?:by|are)|"
            r"it\s+is\s+therefore\s+(?:most\s+respectfully\s+)?prayed)\b",
            re.IGNORECASE,
        ),
        0.72,
    ),
    (
        LegalSectionType.RELEVANT_LAWS,
        re.compile(
            r"\b(?:Section\s+\d+(?:\([0-9A-Za-z]+\))?|Article\s+\d+|[A-Z][A-Za-z\s]+Act,?\s*\d{4})\b",
            re.IGNORECASE,
        ),
        0.65,
    ),
]


_EXHIBIT_ROW_RE = re.compile(
    r"^(?:Ex\.?\s*|Exhibit\s+|Annexure\s+)?(?:C|OP|R|P|A)-\d+\b\s*[:\-\s]",
    re.IGNORECASE,
)


def _is_short_heading(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) <= 105 and (stripped.endswith(":") or stripped.isupper()):
        return True
    if len(stripped) <= 80 and not stripped.endswith("."):
        return True
    # Support inline heading prefixes like "RELIEF CLAIMED: ..." or "FACTS: ..."
    if ":" in stripped[:55]:
        prefix = stripped.split(":", 1)[0].strip()
        if len(prefix.split()) <= 6:
            return True
    return False


def detect_legal_structure(
    paragraphs: List[ExtractedParagraph],
) -> Tuple[List[ExtractedParagraph], List[DetectedSection]]:
    """Annotate paragraphs with detected legal section types and summarize section spans."""
    if not paragraphs:
        return [], []

    current_section = LegalSectionType.UNKNOWN
    current_heading: str | None = None
    current_conf = 0.3

    # Check if document has any explicit legal headings; genuinely headingless documents must stay UNKNOWN
    has_explicit_headings = any(
        pattern.search(p.original_text.strip()) and _is_short_heading(p.original_text.strip())
        for p in paragraphs
        for _sec_type, pattern, _conf in _HEADING_PATTERNS
    )

    updated: List[ExtractedParagraph] = []
    para_confidences: List[float] = []

    for para in paragraphs:
        text = para.original_text.strip()
        matched_heading = False

        for sec_type, pattern, conf in _HEADING_PATTERNS:
            if pattern.search(text) and _is_short_heading(text):
                current_section = sec_type
                current_heading = text.split(":", 1)[0].strip()[:80] if ":" in text[:55] and len(text) > 105 else text[:80]
                current_conf = conf
                matched_heading = True
                break

        assigned_section = current_section
        assigned_heading = current_heading
        assigned_conf = current_conf

        # Guard: exhibit table rows (e.g. "C-1: Purchase invoice ...") belong to EVIDENCE, never COURT_REASONING
        if not matched_heading and _EXHIBIT_ROW_RE.match(text):
            assigned_section = LegalSectionType.EVIDENCE
            assigned_heading = assigned_heading or "Evidence Considered"
            assigned_conf = 0.88

        # Conservative secondary content hints only when document has explicit structure
        if not matched_heading and current_section == LegalSectionType.UNKNOWN:
            assigned_section = LegalSectionType.UNKNOWN
            assigned_heading = None
            assigned_conf = 0.3
            if has_explicit_headings:
                for hint_type, hint_re, hint_conf in _CONTENT_HINTS:
                    if hint_re.search(text):
                        assigned_section = hint_type
                        assigned_conf = hint_conf
                        break

        updated.append(
            para.model_copy(
                update={
                    "section_type": assigned_section,
                    "section_heading": assigned_heading,
                }
            )
        )
        para_confidences.append(assigned_conf)

    # Group contiguous paragraphs into DetectedSection objects without retroactive overwriting
    sections: List[DetectedSection] = []
    for para, p_conf in zip(updated, para_confidences):
        if (
            not sections
            or sections[-1].section_type != para.section_type
            or sections[-1].heading != para.section_heading
        ):
            sections.append(
                DetectedSection(
                    section_type=para.section_type,
                    heading=para.section_heading,
                    start_page=para.page_number,
                    end_page=para.page_number,
                    paragraph_ids=[para.paragraph_id],
                    confidence=round(p_conf, 2),
                )
            )
        else:
            sections[-1].end_page = max(sections[-1].end_page, para.page_number)
            sections[-1].paragraph_ids.append(para.paragraph_id)

    return updated, sections


def classify_legal_document_type(paragraphs: List[ExtractedParagraph]) -> LegalDocumentType:
    """Dynamically classify legal genre (judgment, consumer order, legal notice, FIR, rental, headingless)."""
    if not paragraphs:
        return LegalDocumentType.GENERAL_LEGAL
    if all(p.section_type == LegalSectionType.UNKNOWN for p in paragraphs):
        return LegalDocumentType.HEADINGLESS_ORDER

    full_low = "\n".join(p.original_text.lower() for p in paragraphs[:35])
    if any(k in full_low for k in ("first information report", "fir no", "police station", "cognizable offence", "informant", "accused")):
        return LegalDocumentType.FIR_REPORT
    if any(k in full_low for k in ("legal notice", "under instructions from", "you are hereby called upon", "noticee", "demand and timeline")):
        return LegalDocumentType.LEGAL_NOTICE
    if any(k in full_low for k in ("leave and license", "rent agreement", "rental agreement", "lease deed", "licensor", "licensee", "landlord", "monthly rent", "lock-in period")):
        return LegalDocumentType.RENTAL_AGREEMENT
    if any(k in full_low for k in ("consumer disputes redressal", "consumer complaint", "consumer protection act", "opposite party")):
        return LegalDocumentType.CONSUMER_ORDER
    if any(k in full_low for k in ("high court", "supreme court", "writ petition", "civil appeal", "judgment", "coram")):
        return LegalDocumentType.COURT_JUDGMENT
    return LegalDocumentType.GENERAL_LEGAL
