"""Rule + heading-based legal-document structure detector.

Never assumes every document follows a fixed template and marks unrecognizable
blocks as `unknown` rather than inventing missing sections.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from app.schemas.document import DetectedSection, ExtractedParagraph, LegalSectionType

_HEADING_PATTERNS: List[Tuple[LegalSectionType, re.Pattern[str], float]] = [
    (
        LegalSectionType.CASE_DETAILS,
        re.compile(
            r"^(?:in\s+the\s+(?:supreme|high|district|civil|consumer)|before\s+the|"
            r"case\s+no|complaint\s+no|miscellaneous\s+application|between|versus|vs\.?|parties|coram)\b",
            re.IGNORECASE,
        ),
        0.92,
    ),
    (
        LegalSectionType.FACTS,
        re.compile(r"^(?:brief\s+)?facts(?:\s+of\s+the\s+case)?\b[:\-]?", re.IGNORECASE),
        0.95,
    ),
    (
        LegalSectionType.ISSUES,
        re.compile(r"^(?:legal\s+)?issues?(?:\s+framed|\s+for\s+consideration)?\b[:\-]?", re.IGNORECASE),
        0.95,
    ),
    (
        LegalSectionType.ARGUMENTS,
        re.compile(r"^(?:arguments?|submissions?|contentions?)(?:\s+of\s+the\s+parties)?\b[:\-]?", re.IGNORECASE),
        0.93,
    ),
    (
        LegalSectionType.RELEVANT_LAWS,
        re.compile(r"^(?:relevant\s+laws?(?:\s+and\s+sections?)?|statutory\s+provisions?|applicable\s+law)\b[:\-]?", re.IGNORECASE),
        0.93,
    ),
    (
        LegalSectionType.COURT_REASONING,
        re.compile(r"^(?:court\s+reasoning|reasons?|analysis|discussion|findings?)\b[:\-]?", re.IGNORECASE),
        0.93,
    ),
    (
        LegalSectionType.FINAL_ORDER,
        re.compile(r"^(?:final\s+order|order(?:\s+and\s+judgment)?|judgment|relief\s+claimed|demand\s+and\s+timeline|conclusion)\b[:\-]?", re.IGNORECASE),
        0.95,
    ),
    (
        LegalSectionType.IMPORTANT_DATES,
        re.compile(r"^(?:important\s+dates?(?:\s+and\s+compliance)?|deadlines?|compliance\s+schedule)\b[:\-]?", re.IGNORECASE),
        0.94,
    ),
]

_CONTENT_HINTS: List[Tuple[LegalSectionType, re.Pattern[str], float]] = [
    (LegalSectionType.FINAL_ORDER, re.compile(r"\b(?:is\s+directed\s+to|hereby\s+ordered|complaint\s+is\s+(?:partly\s+)?allowed|disposed\s+of|you\s+are\s+hereby\s+called\s+upon)\b", re.IGNORECASE), 0.72),
    (LegalSectionType.RELEVANT_LAWS, re.compile(r"\b(?:Section\s+\d+|Article\s+\d+|Consumer\s+Protection\s+Act|Legal\s+Services\s+Authorities\s+Act)\b", re.IGNORECASE), 0.68),
]


def _is_short_heading(text: str) -> bool:
    stripped = text.strip()
    if stripped.endswith(":") or stripped.isupper():
        return len(stripped) <= 100
    return len(stripped) <= 75 and not stripped.endswith(".")


def detect_legal_structure(
    paragraphs: List[ExtractedParagraph],
) -> Tuple[List[ExtractedParagraph], List[DetectedSection]]:
    """Annotate paragraphs with detected legal section types and summarize section spans."""
    if not paragraphs:
        return [], []

    current_section = LegalSectionType.UNKNOWN
    current_heading: str | None = None
    current_conf = 0.0

    updated: List[ExtractedParagraph] = []
    for idx, para in enumerate(paragraphs):
        text = para.original_text.strip()
        matched_heading = False

        for sec_type, pattern, conf in _HEADING_PATTERNS:
            if pattern.search(text):
                if _is_short_heading(text):
                    current_section = sec_type
                    current_heading = text[:80]
                    current_conf = conf
                    matched_heading = True
                    break

        assigned_section = current_section
        assigned_heading = current_heading

        if not matched_heading and current_section == LegalSectionType.UNKNOWN:
            assigned_section = LegalSectionType.UNKNOWN
            assigned_heading = None

        updated.append(
            para.model_copy(
                update={
                    "section_type": assigned_section,
                    "section_heading": assigned_heading,
                }
            )
        )

    # Group contiguous paragraphs into DetectedSection objects
    sections: List[DetectedSection] = []
    for para in updated:
        if not sections or sections[-1].section_type != para.section_type or sections[-1].heading != para.section_heading:
            conf = 0.9 if para.section_type != LegalSectionType.UNKNOWN else 0.3
            if para.section_type == current_section and current_conf > 0:
                conf = current_conf
            sections.append(
                DetectedSection(
                    section_type=para.section_type,
                    heading=para.section_heading,
                    start_page=para.page_number,
                    end_page=para.page_number,
                    paragraph_ids=[para.paragraph_id],
                    confidence=round(conf, 2),
                )
            )
        else:
            sections[-1].end_page = max(sections[-1].end_page, para.page_number)
            sections[-1].paragraph_ids.append(para.paragraph_id)

    return updated, sections
