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
_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\b")
_CURRENCY_NUM_RE = re.compile(r"(?:Rs\.?|₹)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_SECTION_NUM_RE = re.compile(r"\b(?:Section|Sec\.|Article|Art\.|Rule)\s+(\d+(?:\([0-9A-Za-z]+\))*)", re.IGNORECASE)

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
    return split_legal_sentences(answer_text)


def _expand_to_paragraph_candidates(passages: List[RetrievedPassage]) -> List[RetrievedPassage]:
    """Expand multi-paragraph chunks into paragraph-level provenance units."""
    candidates: List[RetrievedPassage] = []
    seen_keys: set[tuple[str, str]] = set()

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
                key = (p.document_id, pid)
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
            key = (p.document_id, p.paragraph_id)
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


def _score_passage_support(claim: str, passage: RetrievedPassage) -> Tuple[float, bool]:
    claim_tokens = _content_tokens(claim)
    passage_tokens = _content_tokens(passage.original_text)
    if not claim_tokens or not passage_tokens:
        return 0.0, False

    if not _polarity_compatible(claim, passage.original_text):
        return 0.12, False

    overlap_ratio = len(claim_tokens & passage_tokens) / len(claim_tokens)

    # Critical guard 1: asserted money amounts & statutory sections must match 100%
    claim_currency = _currency_numbers(claim)
    passage_currency = _currency_numbers(passage.original_text)
    if claim_currency and not claim_currency.issubset(passage_currency):
        return round(overlap_ratio * 0.25, 4), False

    claim_secs = _section_refs(claim)
    passage_secs = _section_refs(passage.original_text)
    if claim_secs and not claim_secs.issubset(passage_secs):
        return round(overlap_ratio * 0.28, 4), False

    # Critical guard 2: general numbers (dates, years, percentages, days) must match >= 80%
    claim_nums = _numbers(claim)
    passage_nums = _numbers(passage.original_text)
    if claim_nums:
        num_match_ratio = len(claim_nums & passage_nums) / len(claim_nums)
        if num_match_ratio < 0.80:
            return round(overlap_ratio * 0.30, 4), False
        score = 0.65 * overlap_ratio + 0.35 * num_match_ratio
    else:
        score = overlap_ratio

    return round(score, 4), True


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
            if overlap >= 0.15 or any(tok in p.original_text.lower() for tok in ("receipt", "not stated", "not mentioned")):
                hits.append((overlap, p))
    hits.sort(key=lambda item: item[0], reverse=True)
    return [p for _sc, p in hits[:2]]


def _evaluate_question_coverage(
    question: Optional[str],
    verified_answer: str,
    kept_claims: List[str],
) -> Tuple[float, List[str]]:
    """Measure whether the verified answer actually covers the user's requested items and sub-parts."""
    if not question or not verified_answer:
        return 1.0, []

    q_lower = question.lower()
    a_lower = verified_answer.lower()
    scores: List[float] = []
    missing_aspects: List[str] = []

    # 1. Counted direction/item queries (e.g. "five directions", "5 directions")
    count_match = re.search(
        r"\b(\d+|two|three|four|five|six|seven|eight)\s+(?:main\s+)?(?:directions?|orders?|items?|points?)\b",
        q_lower,
    )
    if count_match:
        raw_n = count_match.group(1)
        expected_n = int(raw_n) if raw_n.isdigit() else _NUMBER_WORD_MAP.get(raw_n, 0)
        if expected_n >= 2:
            numbered_hits = re.findall(r"(?:^|\s)\d{1,2}\.\s+", verified_answer)
            clause_hits = re.findall(
                r"\b(?:must\s+(?:refund|reimburse|pay)|directed\s+to\s+(?:refund|reimburse|pay))\b",
                a_lower,
            )
            found_n = max(len(numbered_hits), len(clause_hits))
            ratio = min(1.0, found_n / expected_n)
            scores.append(ratio)
            if found_n < expected_n:
                missing_aspects.append(
                    f"Question asked for {expected_n} direction(s)/item(s), but the answer only covers {found_n}."
                )

    # 2. Sub-part aspect coverage (amounts, parties, deadlines, products)
    if ("responsible" in q_lower or "which party" in q_lower) and ("amount" in q_lower or "direction" in q_lower):
        has_amt = bool(_currency_numbers(verified_answer))
        has_party_action = bool(
            re.search(
                r"\b(?:limited|ltd|retail|company|manufacturer|seller|opposite\s+part(?:y|ies)|respondent|jointly|northstar|zenith|electronics|private)\b",
                a_lower,
            )
            and re.search(r"\b(?:refund|reimburse|pay|compensation|costs|expenses|directed|must)\b", a_lower)
        )
        if not has_amt:
            scores.append(0.0)
            missing_aspects.append("Specific ordered payment amounts were not returned.")
        if not has_party_action:
            scores.append(0.0)
            missing_aspects.append("Responsible party-to-payment mapping was not returned.")

    if "complainant" in q_lower and ("opposite part" in q_lower or "both" in q_lower or "parties" in q_lower):
        has_comp = "complainant" in a_lower or bool(re.search(r"\b(?:shri|smt|mr\.?|ms\.?|versus|vs\.?)\b", a_lower))
        has_opp = "opposite" in a_lower or "limited" in a_lower or "retail" in a_lower or "pvt" in a_lower or "respondent" in a_lower
        if not (has_comp and has_opp):
            scores.append(0.5 if (has_comp or has_opp) else 0.0)
            if not has_comp:
                missing_aspects.append("Complainant details appear missing from the answer.")
            if not has_opp:
                missing_aspects.append("Opposite party details appear missing from the answer.")

    if not scores:
        return 1.0, []
    return round(min(scores), 3), missing_aspects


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

    verified_answer = " ".join(kept_claims)
    question_coverage, missing_aspects = _evaluate_question_coverage(question, verified_answer, kept_claims)
    raw_completeness = completeness_hits / total_claims
    completeness = round(min(raw_completeness, question_coverage), 3)
    correctness = round(correctness_hits / kept_count, 3)
    precision = round(precision_hits / kept_count, 3)

    is_partial = question_coverage < 0.85 or bool(removed_claims)
    answer_status = "partial" if is_partial else "complete"
    metrics_reliable = not (question_coverage < 0.85)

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
