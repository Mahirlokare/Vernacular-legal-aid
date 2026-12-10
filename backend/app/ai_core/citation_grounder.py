"""Evidence and citation-grounding checker (Part 9).

Verifies every factual claim against retrieved source passages, distinguishes
citation completeness, correctness, and precision, strips unsupported claims,
and refuses gracefully when evidence is missing.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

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
    r"\b(?:Rs|Pvt|Ltd|No|Nos|Sec|Art|Mr|Mrs|Ms|Dr|vs|v|St|Co|Hon)\.",
    re.IGNORECASE,
)
_LIST_ITEM_RE = re.compile(r"(^|\s)(\d{1,2})\.\s+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+")
_NUMBER_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\b")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "was", "were", "are",
    "have", "has", "had", "under", "into", "been", "being", "their", "there",
    "court", "commission", "order", "document", "party", "parties", "case",
}


def _content_tokens(text: str) -> set[str]:
    return {w for w in _TOKEN_RE.findall(text.lower()) if len(w) > 2 and w not in _STOPWORDS}


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER_RE.findall(text)}


def split_legal_sentences(text: str) -> List[str]:
    """Split legal text into sentences while preserving Rs., Pvt., Ltd., No., and numbered items."""
    clean = sanitize_untrusted_text(text).strip()
    if not clean:
        return []
    parts: List[str] = []
    for line in clean.splitlines():
        line = line.strip()
        if not line:
            continue
        masked = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", "__DOT__"), line)
        masked = _LIST_ITEM_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}__DOT__ ", masked)
        for sent in _SENTENCE_SPLIT_RE.split(masked):
            restored = sent.replace("__DOT__", ".").strip()
            if restored:
                parts.append(restored)
    return parts


def split_into_claims(answer_text: str) -> List[str]:
    return split_legal_sentences(answer_text)


def _score_passage_support(claim: str, passage: RetrievedPassage) -> Tuple[float, bool]:
    claim_tokens = _content_tokens(claim)
    passage_tokens = _content_tokens(passage.original_text)
    if not claim_tokens or not passage_tokens:
        return 0.0, False

    overlap_ratio = len(claim_tokens & passage_tokens) / len(claim_tokens)
    claim_nums = _numbers(claim)
    passage_nums = _numbers(passage.original_text)

    # Critical guard: if a claim asserts specific numbers/amounts/dates/sections,
    # check that those numbers are actually present in the candidate passage.
    if claim_nums:
        num_match_ratio = len(claim_nums & passage_nums) / len(claim_nums)
        if num_match_ratio < 0.5:
            return round(overlap_ratio * 0.35, 4), False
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


def verify_and_ground_answer(
    candidate_answer: str,
    retrieved_passages: List[RetrievedPassage],
    requires_external_legal_info: bool = False,
    external_legal_note: Optional[str] = None,
) -> GroundingReport:
    """Execute the 7-step Part 9 citation-grounding workflow."""
    if not retrieved_passages or INSUFFICIENT_EVIDENCE_MESSAGE.lower() in candidate_answer.lower():
        return GroundingReport(
            original_answer=candidate_answer,
            verified_answer=INSUFFICIENT_EVIDENCE_MESSAGE,
            is_grounded=False,
            insufficient_evidence=True,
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
            requires_external_legal_info=requires_external_legal_info,
            external_legal_note=external_legal_note,
        )

    verifications: List[ClaimVerification] = []
    kept_claims: List[str] = []
    removed_claims: List[str] = []
    citations_by_key: dict[tuple[str, str], Citation] = {}

    precision_hits = 0
    correctness_hits = 0
    completeness_hits = 0

    for c_idx, claim in enumerate(claims, start=1):
        scored_passages: List[Tuple[float, bool, RetrievedPassage]] = []
        for p in retrieved_passages:
            sc, nums_ok = _score_passage_support(claim, p)
            scored_passages.append((sc, nums_ok, p))

        scored_passages.sort(key=lambda item: item[0], reverse=True)
        best_score, best_nums_ok, best_passage = scored_passages[0]

        if best_score >= 0.42 and best_nums_ok:
            status = ClaimSupportStatus.SUPPORTED
            reason = f"Claim supported by {best_passage.paragraph_id} (score={best_score:.2f})."
        elif best_score >= 0.25 and best_nums_ok:
            status = ClaimSupportStatus.WEAKLY_SUPPORTED
            reason = f"Claim partially supported by {best_passage.paragraph_id} (score={best_score:.2f})."
        else:
            status = ClaimSupportStatus.UNSUPPORTED
            reason = "No retrieved passage provides sufficient factual or numeric support for this claim."

        if status in (ClaimSupportStatus.SUPPORTED, ClaimSupportStatus.WEAKLY_SUPPORTED):
            key = (best_passage.document_id, best_passage.paragraph_id)
            if key not in citations_by_key:
                citations_by_key[key] = _passage_to_citation(best_passage, len(citations_by_key) + 1, best_score)
            cit = citations_by_key[key]
            kept_claims.append(claim)
            completeness_hits += 1
            if status == ClaimSupportStatus.SUPPORTED:
                correctness_hits += 1
                # Precision: check if top-1 passage beat runner-up cleanly or equals highest reranked match
                if len(scored_passages) == 1 or best_score >= scored_passages[1][0]:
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
    completeness = round(completeness_hits / total_claims, 3)
    correctness = round(correctness_hits / kept_count, 3)
    precision = round(precision_hits / kept_count, 3)

    return GroundingReport(
        original_answer=candidate_answer,
        verified_answer=verified_answer,
        is_grounded=True,
        insufficient_evidence=False,
        requires_external_legal_info=requires_external_legal_info,
        external_legal_note=external_legal_note,
        claims=verifications,
        removed_claims=removed_claims,
        citations=list(citations_by_key.values()),
        citation_completeness=completeness,
        citation_correctness=correctness,
        citation_precision=precision,
    )
