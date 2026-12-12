"""Legal date & deadline extractor with clause-level, section-role classification and anti-hallucination rules."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import List, Optional

from app.ai_core.citation_grounder import split_legal_sentences
from app.schemas.deadline import DateCategory, DeadlineExtractionResult, ExtractedDateItem
from app.schemas.document import LegalSectionType, ParsedDocument

_MONTH_PATTERN = (
    r"January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
)
_EXPLICIT_DATE_RE = re.compile(
    rf"\b(\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH_PATTERN})\.?\s+\d{{4}}|"
    rf"(?:{_MONTH_PATTERN})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|"
    r"\d{4}-\d{2}-\d{2}|"
    r"\d{1,2}[./-]\d{1,2}[./-]\d{4})\b",
    re.IGNORECASE,
)
_NUM_WORDS = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|thirty|forty[- ]?five|sixty|ninety)"
_RELATIVE_PERIOD_RE = re.compile(
    rf"\b((?:within|not\s+later\s+than|for\s+a\s+period\s+of)\s+{_NUM_WORDS}\s+(?:days?|weeks?|months?|years?)"
    r"(?:\s+(?:from|of|after)\s+[^.;]+|\s+hereof)?)",
    re.IGNORECASE,
)

_HEARING_HINTS = re.compile(r"\b(?:hearing|listed\s+on|next\s+date|scheduled\s+for|appear\s+on|fixed\s+for)\b", re.IGNORECASE)
_DEADLINE_HINTS = re.compile(
    r"\b(?:on\s+or\s+before|must\s+comply|directed\s+to\b|pay\b.*\bby\b|refund\b.*\bby\b|"
    r"compliance\s+required|on\s+or\s+prior\s+to|by\s+\d{1,2})\b",
    re.IGNORECASE,
)
_EVENT_DEP_HINTS = re.compile(
    r"\b(?:from\s+receipt|from\s+the\s+date\s+of\s+(?:service|receipt)|upon\s+receipt|after\s+notice|from\s+the\s+date\s+of\s+this\s+order|hereof)\b",
    re.IGNORECASE,
)
_RULE_HINTS = re.compile(r"\b(?:limitation|appeal\s+period|Section\s+69|Limitation\s+Act|statutory\s+period)\b", re.IGNORECASE)
_HISTORICAL_HINTS = re.compile(
    r"\b(?:purchased|bought|booked|paid\s+on|deposited\s+on|cancelled|vacated|handed\s+over|"
    r"dated|agreement\s+dated|complaints?\s+dated|supplied|arose\s+on|filed\s+on|executed\s+on)\b",
    re.IGNORECASE,
)
_CLAUSE_SPLIT_RE = re.compile(r"[;]|(?:\s+(?:and|whereas|while)\s+)", re.IGNORECASE)


def normalize_date_string(raw: str) -> Optional[str]:
    text = re.sub(r"(\d{1,2})(?:st|nd|rd|th)\b", r"\1", raw.strip(), flags=re.IGNORECASE)
    text = text.replace("Sept ", "Sep ").replace(".", " " if re.search(r"[A-Za-z]", text) else ".").strip()
    text = re.sub(r"\s+", " ", text)
    for fmt in (
        "%d %B %Y",
        "%d %b %Y",
        "%B %d, %Y",
        "%B %d %Y",
        "%b %d, %Y",
        "%b %d %Y",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
    ):
        try:
            dt = datetime.strptime(text, fmt).date()
            return dt.isoformat()
        except ValueError:
            continue
    return None


def _extract_clause_window(sentence: str, start: int, end: int) -> str:
    """Return the local clause containing [start:end] so mixed historical and future dates classify independently."""
    clauses = _CLAUSE_SPLIT_RE.split(sentence)
    offset = 0
    for clause in clauses:
        idx = sentence.find(clause, offset)
        if idx == -1:
            continue
        c_end = idx + len(clause)
        if idx <= start <= c_end or idx <= end <= c_end:
            return clause.strip()
        offset = c_end
    w_start = max(0, start - 65)
    w_end = min(len(sentence), end + 65)
    return sentence[w_start:w_end]


def _classify_clause_date(
    clause: str,
    full_sentence: str,
    normalized_iso: Optional[str],
    ref_date: date,
    section_type: LegalSectionType,
    is_relative: bool = False,
) -> tuple[DateCategory, str, bool, Optional[str]]:
    # Non-binding demand/argument sections never create binding compliance deadlines
    if section_type in (LegalSectionType.RELIEF_CLAIMED, LegalSectionType.ARGUMENTS):
        if normalized_iso and date.fromisoformat(normalized_iso) < ref_date:
            return (
                DateCategory.PAST_DATE,
                "Historical date referenced in party's claim or submission.",
                False,
                None,
            )
        return (
            DateCategory.UNCERTAIN_DATE,
            "Date or timeline appears inside party's claimed relief or arguments rather than a binding court order.",
            True,
            "Check Final Order section to confirm whether the court adopted this timeline.",
        )

    if is_relative:
        if _EVENT_DEP_HINTS.search(clause) or _EVENT_DEP_HINTS.search(full_sentence):
            return (
                DateCategory.EVENT_DEPENDENT_DEADLINE,
                "Deadline depends on a trigger event (e.g., date of receipt/service/order) not fixed as a calendar date.",
                True,
                "Verify actual trigger date of receipt/service/order before counting days.",
            )
        if _RULE_HINTS.search(clause) or _RULE_HINTS.search(full_sentence):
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

    if _HEARING_HINTS.search(clause):
        if parsed_dt >= ref_date:
            return (
                DateCategory.FUTURE_HEARING_DATE,
                "Clause indicates a scheduled future court/compliance hearing.",
                False,
                None,
            )
        return (
            DateCategory.PAST_DATE,
            "Hearing or appearance date has already passed relative to the reference date.",
            False,
            None,
        )

    # Check historical hints specifically on the local clause FIRST so mixed sentences classify both accurately
    if _HISTORICAL_HINTS.search(clause) and not _DEADLINE_HINTS.search(clause):
        return (
            DateCategory.PAST_DATE,
            "Historical event or transaction date mentioned in the facts/caption.",
            False,
            None,
        )

    if _DEADLINE_HINTS.search(clause) or (
        parsed_dt >= ref_date
        and section_type in (LegalSectionType.FINAL_ORDER, LegalSectionType.IMPORTANT_DATES)
        and ("directed" in full_sentence.lower() or "comply" in full_sentence.lower() or "on or before" in full_sentence.lower())
    ):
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

    if parsed_dt < ref_date:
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


_CATEGORY_SORT_ORDER = {
    DateCategory.EXPLICIT_DEADLINE: 0,
    DateCategory.FUTURE_HEARING_DATE: 1,
    DateCategory.EVENT_DEPENDENT_DEADLINE: 2,
    DateCategory.RULE_INFERRED_DEADLINE: 3,
    DateCategory.UNCERTAIN_DATE: 4,
    DateCategory.PAST_DATE: 5,
}


def extract_deadlines_from_document(
    parsed_doc: ParsedDocument,
    reference_date: Optional[date] = None,
) -> DeadlineExtractionResult:
    """Extract and classify dates and deadlines per clause & section role with paragraph citations."""
    ref = reference_date or date.today()
    items: List[ExtractedDateItem] = []
    seen_keys: set[tuple[str, str]] = set()
    counter = 1

    for para in parsed_doc.paragraphs:
        sentences = split_legal_sentences(para.original_text)
        for sent in sentences:
            for match in _EXPLICIT_DATE_RE.finditer(sent):
                expr = match.group(1).strip()
                norm = normalize_date_string(expr)
                key = (para.paragraph_id, expr.lower())
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                clause = _extract_clause_window(sent, match.start(), match.end())
                cat, reason, ext_req, ext_ref = _classify_clause_date(
                    clause, sent, norm, ref, para.section_type, is_relative=False
                )
                items.append(
                    ExtractedDateItem(
                        date_id=f"dt_{counter:03d}",
                        document_id=parsed_doc.document_id,
                        original_expression=expr,
                        normalized_date=norm,
                        category=cat,
                        associated_event=clause[:140],
                        surrounding_sentence=sent,
                        page_number=para.page_number,
                        paragraph_id=para.paragraph_id,
                        reason=reason,
                        requires_external_verification=ext_req,
                        external_rule_reference=ext_ref,
                    )
                )
                counter += 1

            for match in _RELATIVE_PERIOD_RE.finditer(sent):
                expr = match.group(1).strip()
                key = (para.paragraph_id, expr.lower())
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                clause = _extract_clause_window(sent, match.start(), match.end())
                cat, reason, ext_req, ext_ref = _classify_clause_date(
                    clause, sent, None, ref, para.section_type, is_relative=True
                )
                items.append(
                    ExtractedDateItem(
                        date_id=f"dt_{counter:03d}",
                        document_id=parsed_doc.document_id,
                        original_expression=expr,
                        normalized_date=None,
                        category=cat,
                        associated_event=clause[:140],
                        surrounding_sentence=sent,
                        page_number=para.page_number,
                        paragraph_id=para.paragraph_id,
                        reason=reason,
                        requires_external_verification=ext_req,
                        external_rule_reference=ext_ref,
                    )
                )
                counter += 1

    items.sort(key=lambda it: (_CATEGORY_SORT_ORDER.get(it.category, 9), it.normalized_date or "9999-99-99"))
    return DeadlineExtractionResult(
        document_id=parsed_doc.document_id,
        reference_date=ref.isoformat(),
        items=items,
    )
