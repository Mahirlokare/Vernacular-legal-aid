"""Extract and reconcile dates using local, source-linked context.

Calendar arithmetic is limited to explicit anchors. The result is informational
and does not establish legal counting rules or whether an order was complied with.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Optional

from app.ai_core.citation_grounder import split_legal_sentences
from app.schemas.deadline import DateCategory, DateEvidence, DeadlineExtractionResult, ExtractedDateItem
from app.schemas.document import LegalSectionType, ParsedDocument

_MONTH = (
    r"January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec|"
    r"जनवरी|फरवरी|फ़रवरी|फेब्रुवारी|मार्च|अप्रैल|एप्रिल|मई|मे|जून|जुलाई|जुलै|"
    r"अगस्त|ऑगस्ट|सितंबर|सितम्बर|सप्टेंबर|अक्टूबर|अक्टोबर|नवंबर|नवम्बर|नोव्हेंबर|"
    r"दिसंबर|दिसम्बर|डिसेंबर"
)
_LOCAL_MONTHS = {
    word: number for number, words in enumerate((
        "जनवरी", "फरवरी फ़रवरी फेब्रुवारी", "मार्च", "अप्रैल एप्रिल", "मई मे",
        "जून", "जुलाई जुलै", "अगस्त ऑगस्ट", "सितंबर सितम्बर सप्टेंबर",
        "अक्टूबर अक्टोबर", "नवंबर नवम्बर नोव्हेंबर", "दिसंबर दिसम्बर डिसेंबर",
    ), 1) for word in words.split()
}
_DATE = (
    rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH})\.?\s+\d{{4}}|"
    rf"(?:{_MONTH})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}|"
    r"\d{4}-\d{2}-\d{2}|\d{1,2}[./-]\d{1,2}[./-]\d{4}"
)
_EXPLICIT_DATE_RE = re.compile(rf"\b({_DATE})(?![\w\u0900-\u097F])", re.I)
_PARTIAL_DATE_RE = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH})(?![\w\u0900-\u097F])(?!\.?\s+\d{{4}})", re.I)
_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "twenty": 20, "thirty": 30, "forty": 40, "sixty": 60, "ninety": 90,
}
_NUM = r"(?:\d+|twenty(?:[- ]one)?|forty(?:[- ]five)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|thirty|sixty|ninety)"
_RELATIVE_PERIOD_RE = re.compile(
    rf"\b((?:within|not\s+later\s+than|for\s+a\s+period\s+of)\s+"
    rf"(?:a\s+(?:further\s+)?period\s+of\s+)?{_NUM}(?:\s*\([^)]{{1,25}}\))?"
    rf"\s+(?:days?|weeks?|months?|years?)"
    rf"(?:\s+(?:from|of|after)\s+(?:{_DATE}|[^.;\n,]+?(?=\s+(?:and|but|whereas|while)\s+|\s+on\s+(?={_DATE})|[.;,\n]|$))|\s+hereof)?)",
    re.I,
)
_ACTION = re.compile(
    r"\b(refund(?:ed)?|reimburse(?:d)?|pay(?:ment|able|ing)?|paid|file(?:d|s|ing)?|"
    r"submit(?:ted|s|ting)?|appear(?:ance|ed|s|ing)?|comply|compliance|"
    r"deliver(?:ed|y|s)?|deposit(?:ed|s)?|respond(?:ed|s)?|produce(?:d|s)?)\b", re.I
)
_MANDATE = re.compile(
    r"\b(?:must|shall|is\s+to|are\s+to|is\s+(?:hereby\s+)?(?:directed|required|ordered)|"
    r"are\s+(?:hereby\s+)?(?:directed|required|ordered)|directed\s+to|ordered\s+to|"
    r"required\s+to|requested\s+to|called\s+upon\s+to|payment\s+(?:must|shall|is\s+due)|due\s+(?:on|by)|"
    r"deadline\s+(?:is|of|for)|on\s+or\s+before|not\s+later\s+than)\b", re.I
)
_HISTORICAL = re.compile(
    r"\b(?:purchased|bought|purchase|failed|failure|occurred|incident|accident|"
    r"filed|registered|issued|sent|received|served|paid|ordered|dated|pronounced|"
    r"decided|delivered|stopped|complained|previous|earlier|held|took\s+place)\b", re.I
)
_RECORDED_EVENT = re.compile(
    r"\b(?:failed|occurred|happened|took\s+place|purchased|bought|filed|registered|"
    r"received|served|delivered|stopped|complained|held)\b", re.I
)
_HEARING = re.compile(
    r"\b(?:hearing|next\s+(?:listing|date)|listed\s+(?:on|for)|listing|"
    r"appearance|appear\s+on|scheduled\s+(?:for|on)|fixed\s+for|review\s+meeting)\b", re.I
)
_DEADLINE_PREFIX = re.compile(
    r"\b(?:on\s+or\s+before|on\s+or\s+prior\s+to|not\s+later\s+than|"
    r"by|due\s+on|deadline\s+(?:is|of)|before)\s*$", re.I
)
_INTEREST = re.compile(r"\binterest\b", re.I)
_LOCAL_HEARING = re.compile(r"सुनवाई|सुनावणी")
_LOCAL_ACTION = re.compile(r"भुगतान|भरणा|परतावा|वापसी|दाखिल|दाखल|जमा|सादर")
_LOCAL_HISTORY = re.compile(r"खरीदा|खरेदी|खराब|बिघाड|तक्रार केली|शिकायत की|दाखल केले|दर्ज की")
_ORDER_DATE = re.compile(
    rf"\b(?:(?:this|the\s+present)\s+(?:order|judgment)|(?:order|judgment)\s+dated|"
    rf"date\s+of\s+(?:this\s+)?(?:order|judgment))\s*(?:dated|on|is|:)?\s*({_DATE})\b", re.I
)
_ORDER_TRIGGER = re.compile(r"\b(?:date\s+of\s+(?:this\s+|the\s+)?(?:order|judgment)|hereof)\b", re.I)
_EVENT_TRIGGER = re.compile(r"\b(?:receipt|receiving|received|service|served|delivery|communication|payment)\b", re.I)
_OCCURRED_EVENT = re.compile(
    rf"^\s*((?:the\s+)?(?:respondent|opposite\s+party(?:\s+\d+)?|applicant|petitioner|"
    rf"[A-Z][\w'-]*(?:\s+[A-Z][\w'-]*){{0,3}}))\s+"
    rf"(received|was\s+served\s+with|took\s+delivery\s+of)\s+(?:the\s+)?"
    rf"(order|notice|document|judgment)\s+on\s+({_DATE})\b", re.I
)
_PARTY = re.compile(
    r"(?:^|[.;]\s*|\bthat\s+)(?:\d+[.)]\s*|\([a-z]\)\s*)?"
    r"((?i:(?:the\s+)?(?:opposite\s+party(?:\s+\d+)?|respondent(?:\s+\d+)?|"
    r"petitioner|appellant|complainant|defendant(?:\s+\d+)?|applicant|authority))|"
    r"[A-Z][\w'-]*(?:\s+[A-Z][\w'-]*){0,4})\s+"
    r"(?=must\b|shall\b|is\s+(?:directed|required|ordered)|are\s+(?:directed|required|ordered)|will\b)",
)
_ACTION_NAMES = {
    "payment": "pay", "payable": "pay", "paid": "pay", "paying": "pay",
    "refunded": "refund", "reimbursed": "reimburse", "filed": "file",
    "files": "file", "filing": "file", "submitted": "submit", "submits": "submit",
    "submitting": "submit", "appearance": "appear", "appeared": "appear",
    "appears": "appear", "appearing": "appear", "compliance": "comply",
    "deposited": "deposit", "responded": "respond",
}


def normalize_date_string(raw: str) -> Optional[str]:
    """Parse explicit dates, leaving ambiguous slash dates unresolved."""
    raw = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in raw)
    local = re.fullmatch(r"(\d{1,2})\s+(\S+)\s+(\d{4})", raw.strip())
    if local and local[2] in _LOCAL_MONTHS:
        try:
            return date(int(local[3]), _LOCAL_MONTHS[local[2]], int(local[1])).isoformat()
        except ValueError:
            return None
    text = re.sub(r"(\d{1,2})(?:st|nd|rd|th)\b", r"\1", raw.strip(), flags=re.I)
    text = re.sub(r"(?<=[A-Za-z])\.", "", text)
    text = re.sub(r"\s+", " ", text).replace("Sept ", "Sep ")
    numeric = re.fullmatch(r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4})", text)
    if numeric and numeric[2] == "/" and 1 <= int(numeric[1]) <= 12 and 1 <= int(numeric[3]) <= 12 and numeric[1] != numeric[3]:
        return None
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d, %Y", "%B %d %Y",
                "%b %d, %Y", "%b %d %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _context(text: str, start: int, end: int) -> str:
    """Keep the clause around this occurrence, without borrowing a neighbour's cues."""
    left, right = text[:start], text[end:]
    left = re.split(r";|\b(?:whereas|while|but)\b|\band\s+(?=(?:the\s+)?(?:next|interest|hearing|payment|respondent|opposite\s+party)\b)", left, flags=re.I)[-1]
    right = re.split(r";|\b(?:whereas|while|but)\b|\band\s+(?=(?:the\s+)?(?:next|interest|hearing|payment|respondent|opposite\s+party)\b)", right, flags=re.I)[0]
    return (left[-180:] + text[start:end] + right[:140]).strip()


def _party_action(context: str) -> tuple[Optional[str], Optional[str]]:
    match = _PARTY.search(context)
    party = match[1].strip() if match else None
    action_match = _ACTION.search(context)
    if not action_match:
        local = _LOCAL_ACTION.search(context)
        return party, local[0] if local else None
    action = action_match[1].lower()
    return party, _ACTION_NAMES.get(action, action)


def _hearing_action(context: str) -> str:
    """Describe the proceeding without treating 'compliance' as an instruction."""
    compliance = bool(re.search(r"\bcompliance\s+reporting\s+hearing\b", context, re.I))
    proceeding = "compliance reporting hearing" if compliance else "hearing"
    if re.search(r"\b(?:must|shall|required\s+to|directed\s+to|ordered\s+to)\s+"
                 r"(?:appear|attend)\b", context, re.I):
        return "appear for " + proceeding
    return proceeding


def _clean_period_text(value: str) -> str:
    """Remove surrounding prose punctuation without altering balanced expressions."""
    value = value.strip()
    pairs = {")": "(", "]": "[", "}": "{"}
    while value:
        last = value[-1]
        if last in ".,;:" or (last in pairs and value.count(last) > value.count(pairs[last])):
            value = value[:-1].rstrip()
        else:
            break
    return value


def _historical_period_with_date(sentence: str, period, dates, ref: date, section) -> bool:
    """A dated past event may be described relative to another event."""
    if _MANDATE.search(sentence) or not _RECORDED_EVENT.search(sentence):
        return False
    for match in dates:
        if period.start() <= match.start() < period.end():
            continue
        context = _context(sentence, match.start(), match.end())
        category, _, _ = _classify_date(context, match[1], normalize_date_string(match[1]), ref, section)
        if category == DateCategory.PAST_DATE and _RECORDED_EVENT.search(context):
            return True
    return False


def _duration(expr: str) -> tuple[Optional[int], Optional[str]]:
    match = re.search(rf"\b({_NUM})\s*(?:\([^)]{{1,25}}\))?\s+(days?|weeks?|months?|years?)\b", expr, re.I)
    if not match:
        return None, None
    word = match[1].lower().replace("-", " ")
    if word.isdigit():
        number = int(word)
    else:
        number = sum(_WORDS.get(w, 5 if w == "five" else 0) for w in word.split())
    return (number if number > 0 else None), match[2].lower().rstrip("s")


def _add_period(anchor: str, number: int, unit: str) -> Optional[str]:
    try:
        d = date.fromisoformat(anchor)
        if unit in ("day", "week"):
            return (d + timedelta(days=number * (7 if unit == "week" else 1))).isoformat()
        months = number * (12 if unit == "year" else 1)
        y, m = divmod(d.year * 12 + d.month - 1 + months, 12)
        # Month-end conventions can differ. Do not silently clamp a missing day.
        return date(y, m + 1, d.day).isoformat()
    except (ValueError, OverflowError):
        return None


def _evidence(para, context: str) -> DateEvidence:
    return DateEvidence(page_number=para.page_number, paragraph_id=para.paragraph_id, text=context)


def _join_fragments(paragraphs):
    """Join only recognizable split dates or durations, retaining both sources."""
    ordered = sorted(paragraphs, key=lambda p: p.order_index)
    joined, sources = [], {}
    i = 0
    while i < len(ordered):
        p = ordered[i]
        if i + 1 < len(ordered):
            q = ordered[i + 1]
            left, right = p.original_text.rstrip(), q.original_text.lstrip()
            split_date = (
                re.search(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTH})$", left, re.I)
                and re.match(r"\d{4}\b", right)
            ) or (
                re.search(r"\b(?:within|by|on|before)\s+\d{1,2}$", left, re.I)
                and re.match(rf"(?:{_MONTH}|days?|weeks?|months?|years?)\b", right, re.I)
            )
            if split_date:
                joined.append(p.model_copy(update={"original_text": left + " " + right}))
                sources[p.paragraph_id] = [p, q]
                i += 2
                continue
        joined.append(p)
        i += 1
    return joined, sources


def _identity(value: Optional[str]) -> str:
    return re.sub(r"^(?:the\s+)?", "", (value or "").lower()).strip()


def _obligation_detail(text: str) -> set[str]:
    """Keep distinct payment components and filing objects apart."""
    amounts = {
        m[1].replace(",", "") for m in re.finditer(r"(?:Rs\.?|₹)\s*([\d,]+(?:\.\d+)?)", text, re.I)
    }
    objects = {
        m[0].lower() for m in re.finditer(
            r"\b(?:compensation|costs|expenses|interest|report|appeal|affidavit|"
            r"application|documents|statement|deposit|fees)\b", text, re.I
        )
    }
    return amounts | objects


def _trigger_kind(text: str) -> Optional[tuple[str, str]]:
    if not _EVENT_TRIGGER.search(text):
        return None
    obj = re.search(r"\b(order|notice|document|judgment)\b", text, re.I)
    if not obj:
        return None
    kind = "service" if re.search(r"\b(?:service|served)\b", text, re.I) else "receipt"
    return kind, obj[1].lower()


def _classify_date(context: str, expr: str, norm: Optional[str], ref: date, section: LegalSectionType):
    if not norm:
        return DateCategory.UNCERTAIN_DATE, "Date is invalid or its numeric format is ambiguous.", True
    before = context[:context.find(expr)]
    after = context[context.find(expr) + len(expr):]
    if re.search(r"ब्याज|व्याज", before) and re.match(r"\s*से\b", after):
        return DateCategory.INTEREST_CALCULATION_DATE, "Interest accrual reference.", False
    if _LOCAL_HEARING.search(context) and re.match(r"\s*(?:को|रोजी|ला|दिवशी)", after):
        if norm >= ref.isoformat():
            return DateCategory.FUTURE_HEARING_DATE, "Scheduled proceeding.", False
        return DateCategory.PAST_DATE, "Recorded previous proceeding.", False
    if (_LOCAL_ACTION.search(context) and re.match(r"\s*(?:तक|पर्यंत|आधी)", after)
        and section not in (LegalSectionType.ARGUMENTS, LegalSectionType.RELIEF_CLAIMED)):
        return DateCategory.EXPLICIT_DEADLINE, "Stated compliance date; verify the source wording.", True
    if _LOCAL_HISTORY.search(context):
        return DateCategory.PAST_DATE, "Date of a recorded event.", False
    if _INTEREST.search(before) and re.search(r"\b(?:from|since|w\.?e\.?f\.?|with\s+effect\s+from)\s*$", before, re.I):
        return DateCategory.INTEREST_CALCULATION_DATE, "Interest accrual reference, separate from payment.", False
    if _HEARING.search(context) and (
        re.search(r"\b(?:on|for|dated|fixed|scheduled|listed)\s*$", before, re.I)
        or re.search(r"\b(?:hearing|listing|appearance)\s*[:–-]\s*$", before, re.I)
    ):
        if re.search(r"\b(?:hearing|appearance)\s+(?:was\s+)?(?:held|took\s+place)\b", before, re.I):
            return DateCategory.PAST_DATE, "Recorded previous proceeding.", False
        if norm >= ref.isoformat():
            return DateCategory.FUTURE_HEARING_DATE, "Scheduled proceeding.", False
        return DateCategory.PAST_DATE, "The scheduled proceeding date has passed.", False
    historical_action = re.search(r"\b(?:filed|paid|received|served|delivered|issued|registered)\b", before, re.I)
    directed = re.search(r"\b(?:must|shall|required|directed|deadline|due|ordered\s+to)\b", before, re.I)
    if historical_action and not directed:
        return DateCategory.PAST_DATE, "Date of a recorded event.", False
    if section not in (LegalSectionType.ARGUMENTS, LegalSectionType.RELIEF_CLAIMED) and _DEADLINE_PREFIX.search(before):
        if _ACTION.search(context) or _MANDATE.search(context):
            return DateCategory.EXPLICIT_DEADLINE, (
                "Stated compliance date." if norm >= ref.isoformat() else
                "Stated compliance date has passed. Verify whether it was met."
            ), norm < ref.isoformat()
    if _HISTORICAL.search(context) or norm < ref.isoformat():
        return DateCategory.PAST_DATE, "Date of a recorded event.", False
    return DateCategory.UNCERTAIN_DATE, "No clear obligation or scheduled event is tied to this date.", True


def extract_deadlines_from_document(
    parsed_doc: ParsedDocument, reference_date: Optional[date] = None,
) -> DeadlineExtractionResult:
    ref = reference_date or date.today()
    items: list[ExtractedDateItem] = []
    paragraphs, fragment_sources = _join_fragments(parsed_doc.paragraphs)
    order_evidence = []
    for p in paragraphs:
        for m in _ORDER_DATE.finditer(p.original_text):
            preceding = p.original_text[max(0, m.start() - 35):m.start()]
            if re.search(r"\b(?:previous|earlier|prior|interim|impugned|challenged|another)\s*$", preceding, re.I):
                continue
            order_evidence.append((normalize_date_string(m[1]), _evidence(p, p.original_text)))
    order_dates = {d for d, _ in order_evidence if d}
    order_date = next(iter(order_dates)) if len(order_dates) == 1 else None
    occurred = []
    for p in paragraphs:
        for sentence in split_legal_sentences(p.original_text):
            m = _OCCURRED_EVENT.search(sentence)
            if m:
                kind = "service" if "served" in m[2].lower() else "receipt"
                norm = normalize_date_string(m[4])
                if norm and norm <= ref.isoformat():
                    occurred.append((kind, m[3].lower(), _identity(m[1]), norm, _evidence(p, sentence)))

    def add(item: ExtractedDateItem):
        expanded = []
        for e in item.evidence:
            if e.paragraph_id in fragment_sources:
                expanded.extend(_evidence(p, p.original_text) for p in fragment_sources[e.paragraph_id])
            else:
                expanded.append(e)
        item.evidence = list({e.paragraph_id: e for e in expanded}.values())
        # Only collapse identical event descriptions or the same obligation.
        for existing in items:
            same_kind = existing.category == item.category
            same_value = (existing.normalized_date or existing.original_expression.lower()) == (
                item.normalized_date or item.original_expression.lower()
            )
            same_obligation = (
                bool(item.action and item.responsible_party)
                and _identity(existing.action) == _identity(item.action)
                and _identity(existing.responsible_party) == _identity(item.responsible_party)
                and existing.trigger_event == item.trigger_event
                and _obligation_detail(existing.associated_event) == _obligation_detail(item.associated_event)
            )
            same_context = re.sub(r"\s+", " ", existing.surrounding_sentence.lower()) == re.sub(
                r"\s+", " ", item.surrounding_sentence.lower()
            )
            if same_kind and same_value and (same_obligation or same_context):
                if item.evidence[0] not in existing.evidence:
                    existing.evidence.extend(item.evidence)
                return
        items.append(item)

    for para in paragraphs:
        for sentence in split_legal_sentences(para.original_text):
            relatives = list(_RELATIVE_PERIOD_RE.finditer(sentence))
            calendar_matches = list(_EXPLICIT_DATE_RE.finditer(sentence))
            alternatives = set()
            for a, b in zip(calendar_matches, calendar_matches[1:]):
                if re.fullmatch(r"\s*(?:or|or alternatively|to)\s*", sentence[a.end():b.start()], re.I):
                    alternatives.update((a.start(), b.start()))
            for match in calendar_matches:
                # A date inside a relative expression is its anchor, not a second deadline.
                if any(r.start() <= match.start() < r.end() for r in relatives):
                    continue
                expr = match[1]
                context = _context(sentence, match.start(), match.end())
                norm = normalize_date_string(expr)
                category, reason, verify = _classify_date(context, expr, norm, ref, para.section_type)
                if match.start() in alternatives:
                    category, reason, verify = (
                        DateCategory.UNCERTAIN_DATE,
                        "The source gives alternative dates or a range. Verify which date applies.",
                        True,
                    )
                party, action = _party_action(context)
                if category == DateCategory.FUTURE_HEARING_DATE:
                    action = _hearing_action(context)
                interest = category == DateCategory.INTEREST_CALCULATION_DATE
                rate = re.search(r"\b\d+(?:\.\d+)?\s*%", context) if interest else None
                principal = re.search(r"(?:Rs\.?|₹)\s*[\d,]+(?:\.\d+)?", context) if interest else None
                end = re.search(r"\buntil\s+[^.;]+", context, re.I) if interest else None
                add(ExtractedDateItem(
                    date_id="", document_id=parsed_doc.document_id, original_expression=expr,
                    normalized_date=norm, category=category, associated_event=context[:160],
                    surrounding_sentence=sentence, page_number=para.page_number, paragraph_id=para.paragraph_id,
                    reason=reason, requires_external_verification=verify, responsible_party=party,
                    action=action, interest_rate=rate[0] if rate else None,
                    principal=principal[0] if principal else None, interest_end=end[0] if end else None,
                    evidence=[_evidence(para, context)],
                ))
            for match in _PARTIAL_DATE_RE.finditer(sentence):
                if any(m.start() <= match.start() < m.end() for m in _EXPLICIT_DATE_RE.finditer(sentence)):
                    continue
                context = _context(sentence, match.start(), match.end())
                add(ExtractedDateItem(
                    date_id="", document_id=parsed_doc.document_id, original_expression=match[0],
                    category=DateCategory.UNCERTAIN_DATE, associated_event=context[:160],
                    surrounding_sentence=sentence, page_number=para.page_number, paragraph_id=para.paragraph_id,
                    reason="The year is not stated in this date expression.",
                    requires_external_verification=True, evidence=[_evidence(para, context)],
                ))
            for match in relatives:
                if _historical_period_with_date(sentence, match, calendar_matches, ref, para.section_type):
                    continue
                expr = _clean_period_text(match[1])
                context = _context(sentence, match.start(), match.end())
                party, action = _party_action(context)
                # A period in a historical account is not an obligation.
                if para.section_type in (LegalSectionType.ARGUMENTS, LegalSectionType.RELIEF_CLAIMED):
                    category = DateCategory.UNCERTAIN_DATE
                elif not (_MANDATE.search(context) and _ACTION.search(context)):
                    category = DateCategory.PAST_DATE if _HISTORICAL.search(context) else DateCategory.UNCERTAIN_DATE
                else:
                    category = DateCategory.EVENT_DEPENDENT_DEADLINE
                trigger_match = re.search(r"\b(?:days?|weeks?|months?|years?)\s+(?:from|of|after)\s+(.+)$", expr, re.I)
                trigger = _clean_period_text(trigger_match[1]) if trigger_match else ("hereof" if "hereof" in expr.lower() else None)
                number, unit = _duration(expr)
                anchor = None
                trigger_evidence = []
                if trigger and category == DateCategory.EVENT_DEPENDENT_DEADLINE:
                    direct = _EXPLICIT_DATE_RE.fullmatch(trigger)
                    if direct:
                        anchor = normalize_date_string(trigger)
                    elif _ORDER_TRIGGER.search(trigger):
                        anchor = order_date
                    elif party and (kind := _trigger_kind(trigger)):
                        matches = [
                            entry for entry in occurred
                            if entry[:3] == (*kind, _identity(party))
                        ]
                        dates = {entry[3] for entry in matches}
                        if len(dates) == 1:
                            anchor = next(iter(dates))
                            trigger_evidence = [entry[4] for entry in matches]
                computed = _add_period(anchor, number, unit) if anchor and number and unit else None
                if computed:
                    category = DateCategory.RELATIVE_DEADLINE
                verify = category != DateCategory.RELATIVE_DEADLINE
                reason = (
                    "Calendar period calculated from the stated reference date; verify legal counting rules."
                    if computed else "Trigger or obligation requires verification; no calendar deadline inferred."
                )
                duration_match = re.match(r".*?\b(?:days?|weeks?|months?|years?)\b", expr, re.I)
                evidence = [_evidence(para, context)]
                evidence.extend(e for e in trigger_evidence if e not in evidence)
                if computed and trigger and _ORDER_TRIGGER.search(trigger):
                    evidence.extend(e for d, e in order_evidence if d == anchor and e not in evidence)
                add(ExtractedDateItem(
                    date_id="", document_id=parsed_doc.document_id, original_expression=expr,
                    normalized_date=computed, category=category, associated_event=context[:160],
                    surrounding_sentence=sentence, page_number=para.page_number, paragraph_id=para.paragraph_id,
                    reason=reason, trigger_event=trigger, duration=duration_match[0] if duration_match else None,
                    reference_date=anchor, responsible_party=party, action=action,
                    requires_external_verification=verify, evidence=evidence,
                ))

    # Reconcile a calculated period with a calendar deadline only when the
    # action and party agree, or the match is unique and one party is unstated.
    removed: set[int] = set()
    for index, relative in enumerate(items):
        if relative.category not in (DateCategory.RELATIVE_DEADLINE, DateCategory.EVENT_DEPENDENT_DEADLINE) or not relative.action:
            continue
        explicit_link = bool(re.search(
            r"\b(?:this|that|said|same|the\s+same)\s+(?:payment|refund|filing|deadline|period|obligation)\b",
            relative.surrounding_sentence, re.I
        ))
        matches = [
            d for d in items if d.category == DateCategory.EXPLICIT_DEADLINE
            and ((relative.normalized_date and d.normalized_date == relative.normalized_date)
                 or (not relative.normalized_date and explicit_link and relative.trigger_event
                     and _ORDER_TRIGGER.search(relative.trigger_event)))
            and d.action == relative.action
            and (not _obligation_detail(d.associated_event) or not _obligation_detail(relative.associated_event)
                 or _obligation_detail(d.associated_event) == _obligation_detail(relative.associated_event))
            and (not d.responsible_party or not relative.responsible_party
                 or _identity(d.responsible_party) == _identity(relative.responsible_party))
        ]
        if len(matches) == 1:
            target = matches[0]
            target.related_expressions.append(relative.original_expression)
            target.duration = relative.duration
            target.reference_date = relative.reference_date
            target.trigger_event = relative.trigger_event
            target.responsible_party = target.responsible_party or relative.responsible_party
            target.evidence.extend(e for e in relative.evidence if e not in target.evidence)
            if not relative.normalized_date:
                target.requires_external_verification = True
                target.reason += " The related relative period has an unverified reference date."
            removed.add(index)
        elif relative.normalized_date and explicit_link:
            for d in items:
                if (d.category == DateCategory.EXPLICIT_DEADLINE and d.action == relative.action
                    and d.normalized_date != relative.normalized_date
                    and (not d.responsible_party or not relative.responsible_party
                         or _identity(d.responsible_party) == _identity(relative.responsible_party))):
                    d.requires_external_verification = relative.requires_external_verification = True
                    d.reason += " A linked relative period may conflict; verify both expressions."
                    relative.reason += " A linked calendar date may conflict; verify both expressions."
    items = [item for i, item in enumerate(items) if i not in removed]
    priority = {
        DateCategory.EXPLICIT_DEADLINE: 0, DateCategory.RELATIVE_DEADLINE: 1,
        DateCategory.EVENT_DEPENDENT_DEADLINE: 2, DateCategory.FUTURE_HEARING_DATE: 3,
        DateCategory.INTEREST_CALCULATION_DATE: 4, DateCategory.PAST_DATE: 5,
        DateCategory.UNCERTAIN_DATE: 6, DateCategory.RULE_INFERRED_DEADLINE: 7,
    }
    items.sort(key=lambda d: (priority[d.category], d.normalized_date or "9999"))
    for i, item in enumerate(items, 1):
        item.date_id = f"dt_{i:03d}"
    return DeadlineExtractionResult(document_id=parsed_doc.document_id, reference_date=ref.isoformat(), items=items)
