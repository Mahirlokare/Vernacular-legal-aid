"""Reranker implementations (cached CrossEncoder and section-aware Heuristic) and comparison."""

from __future__ import annotations

import logging
import math
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Set

from app.config import get_settings
from app.schemas.retrieval import RerankComparison, RetrievedPassage

_rerank_logger = logging.getLogger("vernacular_legal_aid.reranker")
_WORD_RE = re.compile(r"[a-zA-Z0-9\u0900-\u0D7F]+")
_LEGAL_REF_RE = re.compile(
    r"\b(?:Section\s+\d+(?:\([0-9A-Za-z]+\))?|Article\s+\d+|Rs\.?\s*[\d,]+|₹\s*[\d,]+)\b",
    re.IGNORECASE,
)

_CROSS_ENCODER_CACHE: Dict[str, Any] = {}


def _tokens(text: str) -> Set[str]:
    return {w for w in _WORD_RE.findall((text or "").lower()) if len(w) > 1}


class BaseReranker(ABC):
    name: str

    @abstractmethod
    def rerank(self, query: str, passages: List[RetrievedPassage], top_k: int = 5) -> List[RetrievedPassage]:
        raise NotImplementedError


class HeuristicCrossReranker(BaseReranker):
    """Deterministic CPU-friendly passage reranker distinguishing court orders from complainant demands."""

    name = "heuristic_cross_reranker"

    def rerank(self, query: str, passages: List[RetrievedPassage], top_k: int = 5) -> List[RetrievedPassage]:
        if not passages:
            return []

        q_tokens = _tokens(query)
        q_refs = {m.group(0).lower() for m in _LEGAL_REF_RE.finditer(query)}
        q_lower = query.lower()

        asks_claimed = any(k in q_lower for k in ("relief claimed", "relief sought", "prayer", "prayed", "demanded", "claimed"))
        asks_order = any(k in q_lower for k in ("order", "decide", "decision", "awarded", "directed", "direction", "directions", "pay", "refund", "reimburse", "compensation"))

        scored: List[RetrievedPassage] = []
        for p in passages:
            p_tokens = _tokens(p.original_text)
            overlap = len(q_tokens & p_tokens) / max(1, len(q_tokens))

            section_bonus = 0.0
            if asks_claimed and p.section_type == "relief_claimed":
                section_bonus += 0.25
            elif asks_order:
                if p.section_type == "final_order":
                    section_bonus += 0.25
                    if re.search(r"(?:^|\n|\s)[1-9]\.\s+|\bdirected\s+to\s+(?:refund|pay|reimburse)\b", p.original_text, re.IGNORECASE):
                        section_bonus += 0.18
                elif p.section_type == "relief_claimed":
                    section_bonus -= 0.12

            if any(k in q_lower for k in ("deadline", "date", "when", "before", "hearing", "listing", "receipt")) and p.section_type in ("important_dates", "final_order"):
                section_bonus += 0.22
            if any(k in q_lower for k in ("fact", "happened", "purchased", "deposit", "booking", "defect", "thermostat", "technician", "ticket")) and p.section_type == "facts":
                section_bonus += 0.20
            if any(k in q_lower for k in ("evidence", "exhibit")) and p.section_type == "evidence":
                section_bonus += 0.24
            if any(k in q_lower for k in ("finding", "findings", "warranty", "dispatch")) and p.section_type in ("findings", "court_reasoning"):
                section_bonus += 0.22
            if any(k in q_lower for k in ("section", "act", "law", "limitation")) and p.section_type == "relevant_laws":
                section_bonus += 0.22
            if any(k in q_lower for k in ("who", "complainant", "petitioner", "respondent", "opposite party", "parties", "case no", "court")) and p.section_type == "case_details":
                section_bonus += 0.22

            p_refs = {m.group(0).lower() for m in _LEGAL_REF_RE.finditer(p.original_text)}
            ref_bonus = 0.30 if (q_refs and (q_refs & p_refs)) else 0.0

            rerank_score = round(0.45 * overlap + 0.30 * p.fused_score + section_bonus + ref_bonus, 4)
            scored.append(p.model_copy(update={"rerank_score": rerank_score}))

        scored.sort(key=lambda x: x.rerank_score, reverse=True)
        return scored[:top_k]


class CrossEncoderReranker(BaseReranker):
    """Cached SentenceTransformers CrossEncoder reranker with heuristic fallback if unavailable."""

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.name = model_name
        self._fallback = HeuristicCrossReranker()
        self.is_degraded = False
        self._model = _CROSS_ENCODER_CACHE.get(model_name)
        if self._model is None:
            try:
                from sentence_transformers import CrossEncoder

                self._model = CrossEncoder(model_name, device="cpu")
                _CROSS_ENCODER_CACHE[model_name] = self._model
            except Exception as exc:
                self._model = None
                self.is_degraded = True
                _rerank_logger.warning("cross_encoder_degraded model=%s error=%s", model_name, type(exc).__name__)
                if get_settings().strict_provider_errors:
                    raise RuntimeError(f"Failed to load CrossEncoder '{model_name}': {type(exc).__name__}") from exc

    def rerank(self, query: str, passages: List[RetrievedPassage], top_k: int = 5) -> List[RetrievedPassage]:
        if not passages:
            return []
        if self._model is None:
            return self._fallback.rerank(query, passages, top_k=top_k)

        pairs = [(query, p.original_text) for p in passages]
        scores = self._model.predict(pairs)
        q_lower = query.lower()
        asks_claimed = any(k in q_lower for k in ("relief claimed", "relief sought", "prayer", "prayed", "demanded", "claimed"))
        asks_order = any(k in q_lower for k in ("order", "decide", "decision", "awarded", "directed", "direction", "directions", "pay", "refund", "reimburse", "compensation"))

        scored = []
        for p, raw_sc in zip(passages, scores):
            # Convert raw CrossEncoder logit to smooth (0, 1) and apply legal section guardrails
            base = 1.0 / (1.0 + math.exp(-max(-12.0, min(12.0, float(raw_sc)))))
            bonus = 0.0
            if asks_claimed and p.section_type == "relief_claimed":
                bonus += 0.20
            elif asks_order:
                if p.section_type == "final_order":
                    bonus += 0.22
                    if re.search(r"(?:^|\n|\s)[1-9]\.\s+|\bdirected\s+to\s+(?:refund|pay|reimburse)\b", p.original_text, re.IGNORECASE):
                        bonus += 0.14
                elif p.section_type == "relief_claimed":
                    bonus -= 0.18
            scored.append(p.model_copy(update={"rerank_score": round(base + bonus, 4)}))
        scored.sort(key=lambda x: x.rerank_score, reverse=True)
        return scored[:top_k]


def compare_before_after(
    query: str,
    before: List[RetrievedPassage],
    after: List[RetrievedPassage],
) -> RerankComparison:
    b_ids = [p.chunk_id for p in before]
    a_ids = [p.chunk_id for p in after]
    return RerankComparison(
        query=query,
        before_rerank_ids=b_ids,
        after_rerank_ids=a_ids,
        order_changed=(b_ids[: len(a_ids)] != a_ids),
    )


def get_reranker() -> BaseReranker:
    settings = get_settings()
    if settings.reranker_provider.strip().lower() == "cross_encoder":
        return CrossEncoderReranker(settings.reranker_model)
    return HeuristicCrossReranker()
