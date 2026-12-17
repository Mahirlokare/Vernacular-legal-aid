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
    r"dated|agreement\s+dated|complaints?\s+dated|supplied|arose\s+on|filed\s+on|executed\s+on|"
    r"delivered\s+on|visited\s+on|stopped|contacted|sent\s+on|e-?mail(?:ed)?)\b",
    re.IGNORECASE,
)
_CLAUSE_SPLIT_RE = re.compile(r"[;]|(?:\s+(?:and|whereas|while)\s+)", re.IGNORECASE)


def _is_interest_start_date(clause: str, full_sentence: str, expr: str) -> bool:
    escaped = re.escape(expr)
    pat_a = re.compile(
        rf"\binterest\b[^.;]{{0,65}}\b(?:from|w\.?e\.?f\.?|with\s+effect\s+from)\s*{escaped}",
        re.IGNORECASE,
    )
    pat_b = re.compile(
        rf"(?:@|at)\s*\d+(?:\.\d+)?%\s*(?:p\.?a\.?|per\s+annum)?[^.;]{{0,45}}\bfrom\s*{escaped}",
        re.IGNORECASE,
    )
    return bool(pat_a.search(clause) or pat_a.search(full_sentence) or pat_b.search(clause) or pat_b.search(full_sentence))


def _extract_trigger_event(sentence: str) -> Optional[str]:
    m = re.search(
        r"\b(?:from\s+the\s+date\s+(?:on\s+which|of)|from|upon)\s+([^.;]{5,110})",
        sentence,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip().rstrip(",")
    return None


def _describe_event(clause: str, sentence: str, category: DateCategory) -> tuple[str, str]:
    """Return (readable_event_label, canonical_event_bucket) for clean UI display and deduplication."""
    low = f"{clause} {sentence}".lower()
    if category == DateCategory.INTEREST_CALCULATION_DATE:
        return "Interest accrual start date (not a compliance deadline)", "interest_start"
    if category == DateCategory.FUTURE_HEARING_DATE:
        return "Scheduled compliance / hearing listing", "future_hearing"
    if category == DateCategory.EVENT_DEPENDENT_DEADLINE:
        return "Event-dependent compliance window", "event_dep_compliance"
    if category == DateCategory.EXPLICIT_DEADLINE:
        return "Directed compliance / payment deadline", "explicit_deadline"
    if any(w in low for w in ("purchas", "bought", "invoice", "bill")):
        return f"Purchase / invoice event: {clause[:95]}", "purchase"
    if "deliver" in low:
        return f"Product delivery event: {clause[:95]}", "delivery"
    if any(w in low for w in ("stopped", "fault", "defect", "failed")):
        return f"Defect / failure occurrence: {clause[:95]}", "defect"
    if any(w in low for w in ("technician", "visit", "inspect")):
        return f"Technician / inspection visit: {clause[:95]}", "technician_visit"
    if any(w in low for w in ("written", "request", "email", "follow-up", "notice", "contacted")):
        return f"Communication / notice event: {clause[:95]}", "communication"
    if any(w in low for w in ("filed", "filing date", "instituted")):
        return f"Complaint / case filing: {clause[:95]}", "filing"
    if any(w in low for w in ("order date", "pronounced", "decided on")):
        return f"Order pronouncement date: {clause[:95]}", "order_date"
    return clause[:120], re.sub(r"[^a-z0-9]+", " ", clause.lower()).strip()[:48]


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
    expr: str = "",
) -> tuple[DateCategory, str, bool, Optional[str]]:
    # Interest accrual start date must NEVER be misclassified as a passed compliance deadline
    if not is_relative and expr and _is_interest_start_date(clause, full_sentence, expr):
        return (
            DateCategory.INTEREST_CALCULATION_DATE,
            "Date specifies the start of interest accrual (not a compliance or payment deadline).",
            False,
            None,
        )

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
        section_type in (LegalSectionType.FINAL_ORDER, LegalSectionType.IMPORTANT_DATES)
        and (
            "directed" in full_sentence.lower()
            or "comply" in full_sentence.lower()
            or "on or before" in full_sentence.lower()
        )
    ):
        if parsed_dt >= ref_date:
            return (
                DateCategory.EXPLICIT_DEADLINE,
                "Document explicitly directs compliance or payment on or before this date.",
                False,
                None,
            )
        return (
            DateCategory.EXPLICIT_DEADLINE,
            "Explicit compliance deadline has elapsed. Verify from the court record whether the order was complied with.",
            True,
            "Verify compliance with the court or a qualified lawyer.",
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
    DateCategory.INTEREST_CALCULATION_DATE: 4,
    DateCategory.UNCERTAIN_DATE: 5,
    DateCategory.PAST_DATE: 6,
}


def extract_deadlines_from_document(
    parsed_doc: ParsedDocument,
    reference_date: Optional[date] = None,
) -> DeadlineExtractionResult:
    """Extract and classify dates and deadlines per clause & section role with cross-document canonical deduplication."""
    ref = reference_date or date.today()
    items: List[ExtractedDateItem] = []
    seen_canonical: set[tuple[str, str, str]] = set()
    counter = 1

    for para in parsed_doc.paragraphs:
        sentences = split_legal_sentences(para.original_text)
        for sent in sentences:
            for match in _EXPLICIT_DATE_RE.finditer(sent):
                expr = match.group(1).strip()
                norm = normalize_date_string(expr)
                clause = _extract_clause_window(sent, match.start(), match.end())
                cat, reason, ext_req, ext_ref = _classify_clause_date(
                    clause, sent, norm, ref, para.section_type, is_relative=False, expr=expr
                )
                event_label, event_bucket = _describe_event(clause, sent, cat)
                dedupe_key = (norm or expr.lower(), cat.value, event_bucket)
                if dedupe_key in seen_canonical:
                    continue
                seen_canonical.add(dedupe_key)

                items.append(
                    ExtractedDateItem(
                        date_id=f"dt_{counter:03d}",
                        document_id=parsed_doc.document_id,
                        original_expression=expr,
                        normalized_date=norm,
                        category=cat,
                        associated_event=event_label,
                        surrounding_sentence=sent,
                        page_number=para.page_number,
                        paragraph_id=para.paragraph_id,
                        reason=reason,
                        trigger_event=None,
                        requires_external_verification=ext_req,
                        external_rule_reference=ext_ref,
                    )
                )
                counter += 1

            for match in _RELATIVE_PERIOD_RE.finditer(sent):
                expr = match.group(1).strip()
                clause = _extract_clause_window(sent, match.start(), match.end())
                cat, reason, ext_req, ext_ref = _classify_clause_date(
                    clause, sent, None, ref, para.section_type, is_relative=True, expr=expr
                )
                event_label, event_bucket = _describe_event(clause, sent, cat)
                dedupe_key = (expr.lower(), cat.value, event_bucket)
                if dedupe_key in seen_canonical:
                    continue
                seen_canonical.add(dedupe_key)

                items.append(
                    ExtractedDateItem(
                        date_id=f"dt_{counter:03d}",
                        document_id=parsed_doc.document_id,
                        original_expression=expr,
                        normalized_date=None,
                        category=cat,
                        associated_event=event_label,
                        surrounding_sentence=sent,
                        page_number=para.page_number,
                        paragraph_id=para.paragraph_id,
                        reason=reason,
                        trigger_event=_extract_trigger_event(sent) if cat == DateCategory.EVENT_DEPENDENT_DEADLINE else None,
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
