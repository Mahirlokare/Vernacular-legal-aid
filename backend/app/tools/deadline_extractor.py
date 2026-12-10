"""Legal date & deadline extractor with 6-category classification and strict anti-hallucination rules."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import List, Optional

from app.ai_core.citation_grounder import split_legal_sentences
from app.schemas.deadline import DateCategory, DeadlineExtractionResult, ExtractedDateItem
from app.schemas.document import ParsedDocument

_EXPLICIT_DATE_RE = re.compile(
    r"\b(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})\b",
    re.IGNORECASE,
)
_RELATIVE_PERIOD_RE = re.compile(
    r"\b((?:within|not\s+later\s+than)\s+\d+\s+(?:days?|weeks?|months?|years?)\s+(?:from|of|after)\s+[^.;,]+)",
    re.IGNORECASE,
)

_HEARING_HINTS = re.compile(r"\b(?:hearing|listed\s+on|next\s+date|scheduled\s+for|appear\s+on)\b", re.IGNORECASE)
_DEADLINE_HINTS = re.compile(r"\b(?:on\s+or\s+before|must\s+comply|directed\s+to\s+.*?\bby\b|within\s+\d+\s+days?|pay\s+.*\bby\b|compliance\s+required)\b", re.IGNORECASE)
_EVENT_DEP_HINTS = re.compile(r"\b(?:from\s+receipt|from\s+the\s+date\s+of\s+service|upon\s+receipt|after\s+notice)\b", re.IGNORECASE)
_RULE_HINTS = re.compile(r"\b(?:limitation|appeal\s+period|Section\s+69|Limitation\s+Act)\b", re.IGNORECASE)
_HISTORICAL_HINTS = re.compile(r"\b(?:purchased|booked|cancelled|vacated|handed\s+over|dated|agreement\s+dated|complaints?\s+dated|supplied|arose\s+on|from\s+\d{1,2}\s+\w+\s+\d{4})\b", re.IGNORECASE)


def normalize_date_string(raw: str) -> Optional[str]:
    text = raw.strip()
    for fmt in ("%d %B %Y", "%d %b %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            dt = datetime.strptime(text, fmt).date()
            return dt.isoformat()
        except ValueError:
            continue
    return None


def _classify_sentence_date(
    sentence: str,
    normalized_iso: Optional[str],
    ref_date: date,
    is_relative: bool = False,
) -> tuple[DateCategory, str, bool, Optional[str]]:
    if is_relative:
        if _EVENT_DEP_HINTS.search(sentence):
            return (
                DateCategory.EVENT_DEPENDENT_DEADLINE,
                "Deadline depends on a trigger event (e.g., date of receipt/service) not fixed in the text.",
                True,
                "Verify actual date of receipt/service before counting days.",
            )
        if _RULE_HINTS.search(sentence):
            return (
                DateCategory.RULE_INFERRED_DEADLINE,
                "Time period references a statutory rule rather than a calendar date.",
                True,
                "Verify applicable statutory provision on India Code (https://www.indiacode.nic.in).",
            )
        return (
            DateCategory.EVENT_DEPENDENT_DEADLINE,
            "Relative time period stated in document; confirm trigger date before computing calendar deadline.",
            True,
            None,
        )

    if normalized_iso is None:
        return (
            DateCategory.UNCERTAIN_DATE,
            "Date format could not be unambiguously normalized.",
            True,
            None,
        )

    parsed_dt = date.fromisoformat(normalized_iso)

    if _HEARING_HINTS.search(sentence):
        if parsed_dt >= ref_date:
            return (
                DateCategory.FUTURE_HEARING_DATE,
                "Sentence indicates a scheduled future court/compliance hearing.",
                False,
                None,
            )
        return (
            DateCategory.PAST_DATE,
            "Hearing or appearance date has already passed relative to the reference date.",
            False,
            None,
        )

    if _DEADLINE_HINTS.search(sentence) and not _HISTORICAL_HINTS.search(sentence):
        if parsed_dt >= ref_date:
            return (
                DateCategory.EXPLICIT_DEADLINE,
                "Document explicitly directs compliance or payment on or before this date.",
                False,
                None,
            )
        return (
            DateCategory.PAST_DATE,
            "Stated compliance date has passed relative to the reference date.",
            True,
            "Verify with court or counsel whether compliance occurred or delay condonation applies.",
        )

    if parsed_dt < ref_date or _HISTORICAL_HINTS.search(sentence):
        return (
            DateCategory.PAST_DATE,
            "Historical event or document issue date mentioned in the facts/caption.",
            False,
            None,
        )

    return (
        DateCategory.UNCERTAIN_DATE,
        "Date appears in future context without an explicit hearing or mandatory deadline keyword.",
        True,
        None,
    )


def extract_deadlines_from_document(
    parsed_doc: ParsedDocument,
    reference_date: Optional[date] = None,
) -> DeadlineExtractionResult:
    """Extract and classify dates and deadlines from a ParsedDocument with paragraph citations."""
    ref = reference_date or date.today()
    items: List[ExtractedDateItem] = []
    seen_keys: set[tuple[str, str]] = set()
    counter = 1

    for para in parsed_doc.paragraphs:
        sentences = split_legal_sentences(para.original_text)
        for sent in sentences:
            # 1. Explicit calendar dates
            for match in _EXPLICIT_DATE_RE.finditer(sent):
                expr = match.group(1).strip()
                norm = normalize_date_string(expr)
                key = (para.paragraph_id, expr.lower())
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                cat, reason, ext_req, ext_ref = _classify_sentence_date(sent, norm, ref, is_relative=False)
                items.append(
                    ExtractedDateItem(
                        date_id=f"dt_{counter:03d}",
                        document_id=parsed_doc.document_id,
                        original_expression=expr,
                        normalized_date=norm,
                        category=cat,
                        associated_event=sent[:140],
                        surrounding_sentence=sent,
                        page_number=para.page_number,
                        paragraph_id=para.paragraph_id,
                        reason=reason,
                        requires_external_verification=ext_req,
                        external_rule_reference=ext_ref,
                    )
                )
                counter += 1

            # 2. Relative / conditional periods (never compute fake calendar dates!)
            for match in _RELATIVE_PERIOD_RE.finditer(sent):
                expr = match.group(1).strip()
                key = (para.paragraph_id, expr.lower())
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                cat, reason, ext_req, ext_ref = _classify_sentence_date(sent, None, ref, is_relative=True)
                items.append(
                    ExtractedDateItem(
                        date_id=f"dt_{counter:03d}",
                        document_id=parsed_doc.document_id,
                        original_expression=expr,
                        normalized_date=None,
                        category=cat,
                        associated_event=sent[:140],
                        surrounding_sentence=sent,
                        page_number=para.page_number,
                        paragraph_id=para.paragraph_id,
                        reason=reason,
                        requires_external_verification=ext_req,
                        external_rule_reference=ext_ref,
                    )
                )
                counter += 1

    return DeadlineExtractionResult(
        document_id=parsed_doc.document_id,
        reference_date=ref.isoformat(),
        items=items,
    )
