"""Document-grounded multilingual Q&A engine (Parts 8 & 9)."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from app.ai_core.citation_grounder import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    _expand_to_paragraph_candidates,
    split_legal_sentences,
    verify_and_ground_answer,
)
from app.ai_core.llm_client import LLMClient, format_passages_for_prompt, sanitize_untrusted_text
from app.ai_core.prompts import QA_PROMPT
from app.processing.languages import detect_language, validate_language
from app.processing.translator import translate_text
from app.retrieval.hybrid_retriever import HybridRetriever
from app.schemas.qa import DisclaimerBlock, EvidenceBreakdown, QARequest, QAResponse
from app.schemas.retrieval import RetrievalQuery, RetrievedPassage

_DOC_SPECIFIC_HINTS = re.compile(
    r"\b(?:this\s+document|this\s+order|this\s+judgment|this\s+notice|my\s+case|"
    r"court\s+decide|parties\s+to\s+do|important\s+dates|deadline\s+in\s+this|paragraph)\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u0D7F]+")
_STOPWORDS = {
    "what", "when", "where", "which", "who", "whom", "how", "the", "is", "are", "was",
    "were", "did", "does", "do", "for", "from", "with", "that", "this", "and",
    "or", "in", "on", "to", "of", "by", "about", "there", "any", "mean", "please", "much",
}

_TARGET_ASK_RE = re.compile(
    r"\b(?:what\s+(?:is|was|are|were)\s+(?:the\s+)?|which\s+)([a-zA-Z]+(?:\s+[a-zA-Z]+){0,3})",
    re.IGNORECASE,
)
_GENERIC_HEAD_NOUNS = {"amount", "number", "date", "period", "sum", "details", "value", "total"}
# Allow common paraphrases only when asking about a single broad legal noun
_TARGET_SYNONYM_HINTS = {
    "award": {"compensation", "refund", "pay", "directed", "costs", "damages"},
    "decision": {"order", "ordered", "directed", "allowed", "dismissed", "held"},
    "outcome": {"order", "ordered", "allowed", "dismissed", "directed", "disposed"},
    "penalty": {"fine", "compensation", "damages", "interest", "costs"},
    "deadline": {"before", "within", "days", "date", "comply"},
}


def _classify_query_intent(question_en: str) -> str:
    q = (question_en or "").lower()
    if any(k in q for k in ("relief claimed", "relief sought", "prayer", "prayed", "demanded")):
        return "relief_claimed"
    if any(k in q for k in ("final order", "court order", "commission order", "decide", "decision", "award", "directed to pay", "refund", "compensation", "verdict")):
        return "final_order"
    if any(k in q for k in ("deadline", "due date", "on or before", "within how many", "hearing date", "last date")):
        return "deadlines"
    if any(k in q for k in ("who filed", "who is the complainant", "who is the opposite", "parties", "case number", "which court", "which commission")):
        return "parties_case_info"
    if any(k in q for k in ("section", "which act", "which law", "limitation", "statute")):
        return "relevant_laws"
    if any(k in q for k in ("why did", "reasoning", "reason", "finding")):
        return "reasoning"
    if any(k in q for k in ("fact", "happened", "purchased", "when did", "how much")):
        return "facts"
    return "general"


def _token_match_ratio(q_tokens: set[str], s_tokens: set[str]) -> float:
    if not q_tokens or not s_tokens:
        return 0.0
    hits = 0.0
    for qt in q_tokens:
        if qt in s_tokens:
            hits += 1.0
        elif len(qt) >= 5 and any(st.startswith(qt[:4]) for st in s_tokens if len(st) >= 4):
            hits += 0.75
    return hits / len(q_tokens)


def _extractive_candidate_answer(question_en: str, passages: List[RetrievedPassage]) -> str:
    """Intent-aware grounded answer builder when LLM_PROVIDER=extractive_grounded."""
    if not passages:
        return INSUFFICIENT_EVIDENCE_MESSAGE

    para_candidates = _expand_to_paragraph_candidates(passages) or passages
    q_tokens = {w for w in _TOKEN_RE.findall(question_en.lower()) if len(w) > 2 and w not in _STOPWORDS}
    combined_passage_text = " ".join(p.original_text.lower() for p in para_candidates[:8])

    m_target = _TARGET_ASK_RE.search(question_en)
    if m_target:
        target_words = [
            w for w in _TOKEN_RE.findall(m_target.group(1).lower())
            if len(w) > 2 and w not in _STOPWORDS
        ]
        specific_modifiers = [w for w in target_words if w not in _GENERIC_HEAD_NOUNS]
        check_words = specific_modifiers or target_words
        if check_words:
            direct_hit = any(w in combined_passage_text for w in check_words)
            synonym_hit = (
                len(check_words) == 1
                and any(syn in combined_passage_text for syn in _TARGET_SYNONYM_HINTS.get(check_words[0], set()))
            )
            if not direct_hit and not synonym_hit:
                return INSUFFICIENT_EVIDENCE_MESSAGE

    intent = _classify_query_intent(question_en)
    has_final_order_para = any(p.section_type == "final_order" for p in para_candidates)
    scored_sents: List[Tuple[float, str]] = []

    for rank_idx, p in enumerate(para_candidates[:10]):
        clean_text = sanitize_untrusted_text(p.original_text)
        sents = split_legal_sentences(clean_text)
        for sent in sents:
            if sent.isupper() or (sent.endswith(":") and len(sent) < 75):
                continue
            s_tokens = {w for w in _TOKEN_RE.findall(sent.lower()) if len(w) > 2 and w not in _STOPWORDS}
            overlap = _token_match_ratio(q_tokens, s_tokens)
            if overlap <= 0.0:
                continue

            bonus = 0.14 if p.source_type == "user_document" else 0.04
            rank_bonus = 0.08 / (rank_idx + 1)

            sec = p.section_type
            intent_bonus = 0.0
            if intent == "final_order":
                if sec == "final_order":
                    intent_bonus = 0.24
                elif sec == "relief_claimed" and has_final_order_para:
                    intent_bonus = -0.25
            elif intent == "relief_claimed" and sec == "relief_claimed":
                intent_bonus = 0.24
            elif intent == "deadlines" and sec in ("important_dates", "final_order"):
                intent_bonus = 0.20
            elif intent == "parties_case_info" and sec == "case_details":
                intent_bonus = 0.20
            elif intent == "relevant_laws" and sec == "relevant_laws":
                intent_bonus = 0.18
            elif intent == "reasoning" and sec == "court_reasoning":
                intent_bonus = 0.18

            scored_sents.append((overlap + bonus + rank_bonus + intent_bonus, sent))

    scored_sents.sort(key=lambda item: item[0], reverse=True)
    selected: List[str] = []
    for score, sent in scored_sents:
        if score < 0.28:
            continue
        if sent not in selected:
            selected.append(sent)
        if len(selected) >= 3:
            break

    if not selected:
        return INSUFFICIENT_EVIDENCE_MESSAGE
    return " ".join(selected)


class GroundedQAEngine:
    """Orchestrates multilingual translation, hybrid retrieval, LLM generation, and citation grounding."""

    def __init__(
        self,
        retriever: Optional[HybridRetriever] = None,
        llm_client: Optional[LLMClient] = None,
    ) -> None:
        self.retriever = retriever or HybridRetriever()
        self.llm = llm_client or LLMClient()

    def answer_question(self, req: QARequest, owner_id: str) -> QAResponse:
        target_lang = req.language.strip().lower()
        validate_language(target_lang)

        detected_q_lang = detect_language(req.question, hint=target_lang)
        warnings: List[str] = []
        if detected_q_lang != "en":
            q_trans = translate_text(req.question, target_lang="en", source_lang=detected_q_lang)
            question_en = q_trans.translated_text
            if q_trans.is_fallback and q_trans.warning:
                warnings.append(f"Query translation notice: {q_trans.warning}")
        else:
            question_en = req.question

        # Question-first mode without an uploaded document
        if not req.document_id:
            if _DOC_SPECIFIC_HINTS.search(question_en):
                msg_en = (
                    "Please upload your legal document (court judgment, order, or notice) first so I can "
                    "check its exact paragraphs, dates, and orders with verified citations."
                )
                out_msg = (
                    translate_text(msg_en, target_lang=target_lang, source_lang="en").translated_text
                    if target_lang != "en"
                    else msg_en
                )
                return QAResponse(
                    question=req.question,
                    document_id=None,
                    language=target_lang,
                    answer=out_msg,
                    original_english_answer=msg_en,
                    needs_document_upload=True,
                    insufficient_evidence=True,
                    evidence_breakdown=EvidenceBreakdown(
                        cannot_be_determined=["No user document has been uploaded yet for document-specific facts."]
                    ),
                    possible_next_steps=["Upload a PDF document on the Upload screen to inspect its contents."],
                    disclaimer=DisclaimerBlock(),
                )

            ret = self.retriever.retrieve(
                RetrievalQuery(
                    query=question_en,
                    owner_id=owner_id,
                    document_ids=[],
                    include_external_sources=True,
                    top_k=4,
                )
            )
            combined_passages = ret.external_passages
        else:
            ret = self.retriever.retrieve(
                RetrievalQuery(
                    query=question_en,
                    owner_id=owner_id,
                    document_ids=[req.document_id],
                    include_external_sources=req.include_external_sources,
                    top_k=5,
                )
            )
            combined_passages = ret.user_passages + ret.external_passages

        if not ret.has_sufficient_evidence or not combined_passages:
            if target_lang != "en":
                ref_trans = translate_text(INSUFFICIENT_EVIDENCE_MESSAGE, target_lang=target_lang, source_lang="en")
                out_refusal = ref_trans.translated_text
                trans_engine = ref_trans.translation_engine
            else:
                out_refusal = INSUFFICIENT_EVIDENCE_MESSAGE
                trans_engine = "identity"
            return QAResponse(
                question=req.question,
                document_id=req.document_id,
                language=target_lang,
                answer=out_refusal,
                original_english_answer=INSUFFICIENT_EVIDENCE_MESSAGE,
                insufficient_evidence=True,
                evidence_breakdown=EvidenceBreakdown(
                    cannot_be_determined=["The uploaded document and verified external sources lack sufficient evidence for this question."]
                ),
                possible_next_steps=[
                    "Check the original source paragraphs directly or consult a qualified lawyer / DLSA (Helpline 15100)."
                ],
                disclaimer=DisclaimerBlock(),
                translation_engine=trans_engine,
            )

        user_text_block = format_passages_for_prompt(ret.user_passages) or "None."
        ext_text_block = format_passages_for_prompt(ret.external_passages) or "None."
        candidate_en, llm_engine, llm_err = self.llm.invoke_prompt_safe(
            QA_PROMPT,
            {
                "question": question_en,
                "evidence_text": user_text_block,
                "external_text": ext_text_block,
            },
        )
        if llm_err:
            warnings.append(llm_err)
        if not candidate_en:
            candidate_en = _extractive_candidate_answer(question_en, combined_passages)

        requires_ext = bool(ret.external_passages and not ret.user_passages)
        ext_note = (
            "Statutory context retrieved from verified external India Code / NALSA reference sources."
            if ret.external_passages
            else None
        )
        grounding = verify_and_ground_answer(
            candidate_answer=candidate_en,
            retrieved_passages=combined_passages,
            requires_external_legal_info=requires_ext,
            external_legal_note=ext_note,
        )

        verified_en = grounding.verified_answer
        translation_engine = "identity"
        if target_lang != "en":
            trans_res = translate_text(verified_en, target_lang=target_lang, source_lang="en")
            final_answer = trans_res.translated_text
            translation_engine = trans_res.translation_engine
            if trans_res.is_fallback and trans_res.warning:
                warnings.append(trans_res.warning)
        else:
            final_answer = verified_en

        uncertain_claims = [
            cl.claim_text for cl in grounding.claims if cl.status.value == "weakly_supported"
        ]
        uncertain_claims.extend(list(dict.fromkeys(warnings)))

        breakdown = EvidenceBreakdown(
            explicit_document_facts=[
                c.original_source_text for c in grounding.citations if c.source_type == "user_document"
            ],
            verified_external_sources=[
                c.original_source_text for c in grounding.citations if c.source_type == "external_legal_source"
            ],
            inferred_or_uncertain=uncertain_claims,
            cannot_be_determined=grounding.removed_claims,
        )

        next_steps: List[str] = []
        if req.document_id and not grounding.insufficient_evidence:
            next_steps.append("Review the cited original paragraph(s) below to verify exact legal wording.")
            next_steps.append("Use the Deadline Extractor if the document mentions dates or compliance periods.")
        if grounding.insufficient_evidence:
            next_steps.append("Consult a qualified advocate or call NALSA Helpline 15100 for guidance.")

        return QAResponse(
            question=req.question,
            document_id=req.document_id,
            language=target_lang,
            answer=final_answer,
            original_english_answer=verified_en,
            needs_document_upload=False,
            insufficient_evidence=grounding.insufficient_evidence,
            evidence_breakdown=breakdown,
            citations=grounding.citations,
            grounding=grounding,
            possible_next_steps=next_steps,
            disclaimer=DisclaimerBlock(),
            translation_engine=translation_engine,
        )
