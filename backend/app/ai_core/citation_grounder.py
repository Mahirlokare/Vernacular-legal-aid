"""Evidence and citation-grounding checker (Part 9).

Verifies every factual claim against individual source paragraphs inside retrieved
passages, enforces strict numeric/entity/polarity verification, distinguishes
citation completeness, correctness, and non-tautological precision, strips
unsupported claims, and refuses gracefully when evidence is missing.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from app.ai_core.llm_client import sanitize_untrusted_text
from app.ai_core.question_parts import assess_parts
from app.schemas.citation import (
    Citation,
    ClaimSupportStatus,
    ClaimVerification,
    GroundingReport,
)
from app.schemas.retrieval import RetrievedPassage

INSUFFICIENT_EVIDENCE_MESSAGE = (
    "I could not find sufficient supporting information in the available document to answer this confidently."
)

_ABBREV_RE = re.compile(
    r"\b(?:Rs|Pvt|Ltd|No|Nos|Sec|Art|Mr|Mrs|Ms|Dr|vs|v|St|Co|Hon|Smt|Shri)\.",
    re.IGNORECASE,
)
_LIST_ITEM_RE = re.compile(r"(^|\s)(\d{1,2})\.\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+(?=[A-Z0-9\u0900-\u0D7F])")
_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u0D7F]+")
# Accepts Indian digit grouping (1,50,000) as one number.
_NUMBER_RE = re.compile(r"\b\d+(?:,\d+)*(?:\.\d+)?%?\b")
_LIST_MARKER_RE = re.compile(r"^\s*(?:\d{1,2}[.)]|\([a-z0-9]{1,4}\))\s+")
_NEGATION_RE = re.compile(
    r"\b(?:not(?!\s+only\b)|never|neither|nor|cannot|without|no(?!\.|\s*\d))\b|n't\b",
    re.IGNORECASE,
)
_CURRENCY_NUM_RE = re.compile(r"(?:Rs\.?|₹)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_SECTION_NUM_RE = re.compile(r"\b(?:Section|Sec\.|Article|Art\.|Rule)\s+(\d+(?:\([0-9A-Za-z]+\))*)", re.IGNORECASE)
_ACT_NAME_RE = re.compile(r"\b(?:[A-Z][A-Za-z]+\s+){1,8}Act(?:,?\s+\d{4})?\b")
_INTERPRETATION_RE = re.compile(
    r"\b(?:section|article|rule)\s+\d+(?:\([0-9A-Za-z]+\))*\s+"
    r"(?:of\s+[^.;]{1,100}?\s+)?"
    r"(?:provides|states|requires|permits|allows|establishes|means|defines|prescribes)\b",
    re.I,
)

_OUTCOME_ALLOWED_RE = re.compile(
    r"\b(?:complaint\s+is\s+(?:partly\s+)?allowed|petition\s+is\s+(?:partly\s+)?allowed|"
    r"appeal\s+is\s+allowed|claim\s+is\s+decreed|is\s+directed\s+to\s+pay|directed\s+to\s+refund)\b",
    re.IGNORECASE,
)
_OUTCOME_REJECTED_RE = re.compile(
    r"\b(?:complaint\s+is\s+dismissed|petition\s+is\s+dismissed|appeal\s+is\s+dismissed|"
    r"claim\s+is\s+rejected|dismissed\s+with\s+costs|no\s+deficiency\s+(?:is\s+)?(?:established|proved)|"
    r"not\s+entitled\s+to\s+any\s+(?:relief|compensation|refund))\b",
    re.IGNORECASE,
)
_EXPLICIT_ABSENCE_RE = re.compile(
    r"\b(?:is|are|was|were|date\s+is|dates\s+are)\s+not\s+(?:stated|mentioned|specified|provided|recorded|available|produced|disclosed|on\s+record)\b|"
    r"\b(?:not\s+(?:stated|mentioned|specified|disclosed|on\s+record)|no\s+(?:dispatch\s+)?record\s+(?:was|is)\s+(?:produced|filed|available)|"
    r"no\s+completed\s+repair\s+report)\b",
    re.IGNORECASE,
)
_NUMBER_WORD_MAP = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "was", "were", "are",
    "have", "has", "had", "under", "into", "been", "being", "their", "there",
    "court", "commission", "order", "document", "party", "parties", "case",
}


def _content_tokens(text: str) -> set[str]:
    return {w for w in _TOKEN_RE.findall((text or "").lower()) if len(w) > 2 and w not in _STOPWORDS}


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text or "")}


def _currency_numbers(text: str) -> set[str]:
    return {m.group(1).replace(",", "") for m in _CURRENCY_NUM_RE.finditer(text or "")}


def _section_refs(text: str) -> set[str]:
    return {m.group(1).lower() for m in _SECTION_NUM_RE.finditer(text or "")}


def _act_names(text: str) -> set[str]:
    return {
        re.sub(r"^the\s+", "", re.sub(r",?\s+\d{4}$", "", m[0].lower()))
        for m in _ACT_NAME_RE.finditer(text)
    }


def _party_amount_associations(text: str) -> Dict[str, set[str]]:
    """Extract explicit party-to-amount links from common payment clauses.

    This deliberately handles only recognizable constructions. Unrecognized
    constructions are not guessed; the original evidence remains authoritative.
    """
    clean = sanitize_untrusted_text(text)
    party = r"([A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,3}(?:\s+No\.?\s*\d+)?)"
    amount = r"(?:an?\s+(?:amount|sum)\s+of\s+)?(?:Rs\.?|₹)\s*([\d,]+(?:\.\d+)?)"
    verb = r"(?:pay|deposit|refund|reimburse)"
    adverb = r"(?:(?:jointly|severally|individually|also|further)\s+)*"
    modal = r"(?:to|shall|must|will)\s+" + adverb + verb
    passive = r"(?:is|are)\s+(?:hereby\s+)?(?:directed|ordered)\s+to\s+" + adverb + verb
    patterns = (
        re.compile(party + r"\s+" + modal + r"\s+" + amount, re.IGNORECASE),
        re.compile(party + r"\s+" + passive + r"\s+" + amount, re.IGNORECASE),
    )
    # "... shall refund Rs. X and pay Rs. Y": the payer carries over only when
    # no new subject appears between "and" and the payment verb.
    continuation = re.compile(
        r"\band\s+(?:to\s+)?" + adverb + verb + r"\s+" + amount, re.IGNORECASE
    )

    associations: Dict[str, set[str]] = {}
    for sentence in split_legal_sentences(clean):
        owners: List[Tuple[int, str]] = []
        for pattern in patterns:
            for match in pattern.finditer(sentence):
                name = match.group(1).strip()
                name = re.sub(
                    r"^(?:(?:the\s+)?court\s+(?:directs?|orders?)|"
                    r"(?:and|or)(?:\s+(?:directs?|orders?))?)\s+",
                    "", name, flags=re.IGNORECASE,
                )
                name = re.sub(
                    r"\s+(?:is|are)\s+(?:hereby\s+)?(?:directed|ordered)$",
                    "", name, flags=re.IGNORECASE,
                )
                name = " ".join(name.lower().split())
                if name:
                    associations.setdefault(name, set()).add(match.group(2).replace(",", "").rstrip("."))
                    owners.append((match.start(), name))
        for match in continuation.finditer(sentence):
            earlier = [o for o in owners if o[0] < match.start()]
            if earlier:
                associations[max(earlier)[1]].add(match.group(1).replace(",", "").rstrip("."))
    return associations


def _same_party(first: str, second: str) -> bool:
    a = re.sub(r"^the\s+", "", first)
    b = re.sub(r"^the\s+", "", second)
    return a == b or a.endswith(" " + b) or b.endswith(" " + a)


def _payer_swapped(claim: str, passage_text: str) -> bool:
    """True when the source links an amount to a payer other than the claimed one."""
    source = _party_amount_associations(passage_text)
    for party, amounts in _party_amount_associations(claim).items():
        for value in amounts:
            payers = [p for p, values in source.items() if value in values]
            if payers and not any(_same_party(party, p) for p in payers):
                return True
    return False


def _negation_flipped(claim: str, passage_text: str) -> bool:
    """True when every closely matching source sentence has the opposite negation."""
    claim_tokens = _content_tokens(claim)
    if not claim_tokens:
        return False
    close = [
        s for s in split_legal_sentences(passage_text)
        if len(claim_tokens & _content_tokens(s)) / len(claim_tokens) >= 0.7
    ]
    negated = bool(_NEGATION_RE.search(claim))
    return bool(close) and all(bool(_NEGATION_RE.search(s)) != negated for s in close)


def split_legal_sentences(text: str) -> List[str]:
    """Split legal text into sentences while preserving Rs., Pvt., Ltd., No., ellipsis, and numbered items."""
    clean = sanitize_untrusted_text(text).strip()
    if not clean:
        return []
    parts: List[str] = []
    for line in clean.splitlines():
        line = line.strip()
        if not line:
            continue
        masked = line.replace("...", "__ELLIPSIS__")
        masked = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", "__DOT__"), masked)
        masked = _LIST_ITEM_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}__DOT__ ", masked)
        for sent in _SENTENCE_SPLIT_RE.split(masked):
            restored = sent.replace("__DOT__", ".").replace("__ELLIPSIS__", "...").strip()
            if restored:
                parts.append(restored)
    return parts


def split_into_claims(answer_text: str) -> List[str]:
    lines = [
        line for line in answer_text.splitlines()
        if not re.fullmatch(r"\s*#{1,6}\s+.+|\s*\*\*[^*\n]+\*\*\s*:?", line)
    ]
    return split_legal_sentences("\n".join(lines))


def _expand_to_paragraph_candidates(passages: List[RetrievedPassage]) -> List[RetrievedPassage]:
    """Expand multi-paragraph chunks into paragraph-level provenance units."""
    candidates: List[RetrievedPassage] = []
    # Oversized paragraphs may span several chunks with the same paragraph ID.
    # Deduplicate repeated spans without discarding distinct text fragments.
    seen_keys: set[tuple[str, str, str]] = set()

    for p in passages:
        spans = getattr(p, "paragraph_spans", None) or []
        if spans:
            for sp in spans:
                pid = str(sp.get("paragraph_id") or p.paragraph_id)
                pg = int(sp.get("page_number") or p.page_number)
                txt = str(sp.get("text") or "").strip()
                sec = str(sp.get("section_type") or p.section_type)
                if not txt:
                    continue
                key = (p.document_id, pid, txt)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                candidates.append(
                    p.model_copy(
                        update={
                            "paragraph_id": pid,
                            "page_number": pg,
                            "original_text": txt,
                            "section_type": sec,
                        }
                    )
                )
        else:
            key = (p.document_id, p.paragraph_id, p.original_text.strip())
            if key not in seen_keys:
                seen_keys.add(key)
                candidates.append(p)
    return candidates


def _polarity_compatible(claim: str, passage_text: str) -> bool:
    claim_allowed = bool(_OUTCOME_ALLOWED_RE.search(claim))
    claim_rejected = bool(_OUTCOME_REJECTED_RE.search(claim))
    p_allowed = bool(_OUTCOME_ALLOWED_RE.search(passage_text))
    p_rejected = bool(_OUTCOME_REJECTED_RE.search(passage_text))

    if claim_allowed and not claim_rejected and p_rejected and not p_allowed:
        return False
    if claim_rejected and not claim_allowed and p_allowed and not p_rejected:
        return False
    return True


def _score_sentence_support(claim: str, passage: RetrievedPassage) -> Tuple[float, bool]:
    claim_tokens = _content_tokens(claim)
    passage_tokens = _content_tokens(passage.original_text)
    if not claim_tokens or not passage_tokens:
        return 0.0, False

    # A request or allegation cannot establish an adjudicated outcome.
    adjudicated = re.search(
        r"\b(?:court|commission|tribunal|authority|judge)\s+(?:held|found|ordered|directed|awarded|ruled)\b",
        claim, re.I,
    )
    if adjudicated and passage.section_type in ("relief_claimed", "arguments", "defence", "complainant_arguments"):
        return 0.0, False
    if adjudicated and re.search(r"\b(?:alleged|claimed|sought|prayed|requested)\b", passage.original_text, re.I) and not re.search(
        r"\b(?:held|found|ordered|directed|awarded|ruled)\b", passage.original_text, re.I
    ):
        return 0.0, False

    if not _polarity_compatible(claim, passage.original_text):
        return 0.12, False
    if _negation_flipped(claim, passage.original_text) or _payer_swapped(claim, passage.original_text):
        return 0.12, False

    overlap_ratio = len(claim_tokens & passage_tokens) / len(claim_tokens)

    words = {w for w in claim_tokens if not w.isdigit()}
    if words and len(words & passage_tokens) / len(words) < 0.5:
        return 0.0, False

    # Critical guard 1: asserted money amounts & statutory sections must match 100%
    claim_currency = _currency_numbers(claim)
    passage_currency = _currency_numbers(passage.original_text)
    if claim_currency and not claim_currency.issubset(passage_currency):
        return round(overlap_ratio * 0.25, 4), False

    claim_secs = _section_refs(claim)
    passage_secs = _section_refs(passage.original_text)
    if claim_secs and not claim_secs.issubset(passage_secs):
        return round(overlap_ratio * 0.28, 4), False
    claim_acts = _act_names(claim)
    if claim_acts and not claim_acts.issubset(_act_names(passage.original_text)):
        return 0.0, False
    if _INTERPRETATION_RE.search(claim) and not _INTERPRETATION_RE.search(passage.original_text):
        # A bare mention does not establish the meaning of a provision.
        return 0.0, False

    # Critical guard 2: every date, year, percentage and day count must be in the source
    claim_nums = _numbers(_LIST_MARKER_RE.sub("", claim))
    passage_nums = _numbers(passage.original_text)
    if claim_nums:
        num_match_ratio = len(claim_nums & passage_nums) / len(claim_nums)
        if num_match_ratio < 1.0:
            return round(overlap_ratio * 0.30, 4), False
        score = 0.65 * overlap_ratio + 0.35 * num_match_ratio
    else:
        score = overlap_ratio

    return round(score, 4), True


def _score_passage_support(claim: str, passage: RetrievedPassage) -> Tuple[float, bool]:
    """Require support within a source sentence rather than mixing unrelated facts."""
    sentences = split_legal_sentences(passage.original_text)
    scores = [
        _score_sentence_support(claim, passage.model_copy(update={"original_text": sentence}))
        for sentence in sentences
    ]
    return max(scores, key=lambda item: (item[1], item[0]), default=(0.0, False))


def _passage_to_citation(passage: RetrievedPassage, idx: int, score: float) -> Citation:
    return Citation(
        citation_id=f"cit_{idx}_{passage.paragraph_id}",
        source_document=passage.document_id,
        page_number=passage.page_number,
        paragraph_id=passage.paragraph_id,
        section_reference=passage.section_heading or passage.section_type,
        original_source_text=passage.original_text,
        source_url=passage.source_url,
        source_type=passage.source_type,
        relevance_score=round(score, 4),
    )


def find_explicit_absence_passages(
    question: str,
    retrieved_passages: List[RetrievedPassage],
) -> List[RetrievedPassage]:
    """Identify document paragraphs that explicitly state the asked fact/date is absent or not recorded."""
    if not retrieved_passages:
        return []
    candidates = _expand_to_paragraph_candidates(retrieved_passages) or retrieved_passages
    q_tokens = _content_tokens(question) - {"exact", "date", "what", "which", "when", "copy"}
    hits: List[Tuple[float, RetrievedPassage]] = []
    for p in candidates:
        if p.source_type != "user_document":
            continue
        if _EXPLICIT_ABSENCE_RE.search(p.original_text):
            p_tokens = _content_tokens(p.original_text)
            overlap = (len(q_tokens & p_tokens) / max(1, len(q_tokens))) if q_tokens else 0.5
            # Even if overlap is small (e.g. "The actual receipt date is not stated."), keep explicit match >= 0.15
            receipt_query = bool(re.search(r"\b(?:receiv(?:e|ed|es|ing)|receipt)\b", question, re.I))
            receipt_source = bool(re.search(r"\b(?:receiv(?:e|ed|es|ing)|receipt)\b", p.original_text, re.I))
            same_object = any(
                re.search(rf"\b{obj}\b", question, re.I) and re.search(rf"\b{obj}\b", p.original_text, re.I)
                for obj in ("order", "notice", "judgment", "document")
            )
            if q_tokens and (overlap >= 0.35 or (receipt_query and receipt_source and same_object)):
                hits.append((overlap, p))
    hits.sort(key=lambda item: item[0], reverse=True)
    return [p for _sc, p in hits[:2]]


def _evaluate_question_coverage(
    question: Optional[str], verified_answer: str, kept_claims: List[str],
) -> Tuple[Optional[float], List[str]]:
    """Estimate explicit requirements independently of citation metrics."""
    if not question or not verified_answer:
        return None, []

    count_match = re.search(
        r"\b(\d+|two|three|four|five|six|seven|eight)\s+(?:main\s+)?(?:directions?|orders?|items?|points?)\b",
        question, re.I,
    )
    if count_match:
        raw = count_match[1].lower()
        expected = int(raw) if raw.isdigit() else _NUMBER_WORD_MAP.get(raw, 0)
        if expected >= 2:
            numbered = set(re.findall(r"(?:^|\s)(\d{1,2})[.)]\s+", verified_answer))
            if numbered:
                found = min(len(numbered), expected)
                missing = [] if found == expected else [
                    f"Question asked for {expected} items, but only {found} numbered items were returned."
                ]
                return round(found / expected, 3), missing
            return None, ["The requested number of items could not be verified."]

    return assess_parts(question, verified_answer)


def verify_and_ground_answer(
    candidate_answer: str,
    retrieved_passages: List[RetrievedPassage],
    requires_external_legal_info: bool = False,
    external_legal_note: Optional[str] = None,
    question: Optional[str] = None,
) -> GroundingReport:
    """Execute the 7-step Part 9 citation-grounding workflow on paragraph-level spans."""
    if not retrieved_passages or INSUFFICIENT_EVIDENCE_MESSAGE.lower() in candidate_answer.lower():
        return GroundingReport(
            original_answer=candidate_answer,
            verified_answer=INSUFFICIENT_EVIDENCE_MESSAGE,
            is_grounded=False,
            insufficient_evidence=True,
            answer_status="insufficient_evidence",
            question_coverage=0.0,
            metrics_reliable=False,
            requires_external_legal_info=requires_external_legal_info,
            external_legal_note=external_legal_note,
            claims=[],
            removed_claims=[],
            citations=[],
            citation_completeness=0.0,
            citation_correctness=0.0,
            citation_precision=0.0,
        )

    claims = split_into_claims(candidate_answer)
    if not claims:
        return GroundingReport(
            original_answer=candidate_answer,
            verified_answer=INSUFFICIENT_EVIDENCE_MESSAGE,
            is_grounded=False,
            insufficient_evidence=True,
            answer_status="insufficient_evidence",
            question_coverage=0.0,
            metrics_reliable=False,
            requires_external_legal_info=requires_external_legal_info,
            external_legal_note=external_legal_note,
        )

    paragraph_candidates = _expand_to_paragraph_candidates(retrieved_passages)
    if not paragraph_candidates:
        paragraph_candidates = retrieved_passages

    verifications: List[ClaimVerification] = []
    kept_claims: List[str] = []
    removed_claims: List[str] = []
    citations_by_key: Dict[tuple[str, str], Citation] = {}

    precision_hits = 0
    correctness_hits = 0
    completeness_hits = 0

    for claim in claims:
        scored_passages: List[Tuple[float, bool, RetrievedPassage]] = []
        for p in paragraph_candidates:
            sc, nums_ok = _score_passage_support(claim, p)
            scored_passages.append((sc, nums_ok, p))

        scored_passages.sort(key=lambda item: item[0], reverse=True)
        best_score, best_nums_ok, best_passage = scored_passages[0]
        runner_up_score = scored_passages[1][0] if len(scored_passages) > 1 else 0.0

        if best_score >= 0.42 and best_nums_ok:
            status = ClaimSupportStatus.SUPPORTED
            reason = f"Claim supported by {best_passage.paragraph_id} (score={best_score:.2f})."
        elif best_score >= 0.25 and best_nums_ok:
            status = ClaimSupportStatus.WEAKLY_SUPPORTED
            reason = f"Claim partially supported by {best_passage.paragraph_id} (score={best_score:.2f})."
        else:
            status = ClaimSupportStatus.UNSUPPORTED
            reason = "No retrieved paragraph provides sufficient factual, numeric, or polarity support for this claim."

        if status in (ClaimSupportStatus.SUPPORTED, ClaimSupportStatus.WEAKLY_SUPPORTED):
            key = (best_passage.document_id, best_passage.paragraph_id)
            if key not in citations_by_key:
                citations_by_key[key] = _passage_to_citation(best_passage, len(citations_by_key) + 1, best_score)
            cit = citations_by_key[key]
            kept_claims.append(claim)
            completeness_hits += 1
            if status == ClaimSupportStatus.SUPPORTED:
                correctness_hits += 1
                # Non-tautological precision: requires strong exact support (>=0.75) OR unambiguous margin over runner-up (>=0.06)
                margin = best_score - runner_up_score
                if len(scored_passages) == 1 or best_score >= 0.75 or margin >= 0.06:
                    precision_hits += 1
            verifications.append(
                ClaimVerification(
                    claim_text=claim,
                    status=status,
                    supporting_citation_ids=[cit.citation_id],
                    reason=reason,
                )
            )
        else:
            removed_claims.append(claim)
            verifications.append(
                ClaimVerification(
                    claim_text=claim,
                    status=status,
                    supporting_citation_ids=[],
                    reason=reason,
                )
            )

    total_claims = len(claims)
    kept_count = len(kept_claims)

    if not kept_claims:
        return GroundingReport(
            original_answer=candidate_answer,
            verified_answer=INSUFFICIENT_EVIDENCE_MESSAGE,
            is_grounded=False,
            insufficient_evidence=True,
            answer_status="insufficient_evidence",
            question_coverage=0.0,
            metrics_reliable=False,
            requires_external_legal_info=requires_external_legal_info,
            external_legal_note=external_legal_note,
            claims=verifications,
            removed_claims=removed_claims,
            citations=[],
            citation_completeness=0.0,
            citation_correctness=0.0,
            citation_precision=0.0,
        )

    if not removed_claims:
        verified_answer = candidate_answer.strip()
    else:
        verified_answer = ("\n" if "\n" in candidate_answer else " ").join(kept_claims)
    question_coverage, missing_aspects = _evaluate_question_coverage(question, verified_answer, kept_claims)
    raw_completeness = completeness_hits / total_claims
    completeness = round(raw_completeness, 3)
    correctness = round(correctness_hits / kept_count, 3)
    precision = round(precision_hits / kept_count, 3)

    is_partial = bool(missing_aspects or removed_claims) or (
        question_coverage is not None and question_coverage < 0.85
    )
    answer_status = "partial" if is_partial else ("complete" if question_coverage is not None else "grounded")
    metrics_reliable = question_coverage is not None and not is_partial

    return GroundingReport(
        original_answer=candidate_answer,
        verified_answer=verified_answer,
        is_grounded=True,
        insufficient_evidence=False,
        answer_status=answer_status,
        question_coverage=question_coverage,
        missing_question_aspects=missing_aspects,
        metrics_reliable=metrics_reliable,
        requires_external_legal_info=requires_external_legal_info,
        external_legal_note=external_legal_note,
        claims=verifications,
        removed_claims=removed_claims,
        citations=list(citations_by_key.values()),
        citation_completeness=completeness,
        citation_correctness=correctness,
        citation_precision=precision,
    )
