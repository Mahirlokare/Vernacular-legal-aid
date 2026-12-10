"""Reranker implementations and before/after ranking comparison."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import List, Set

from app.config import get_settings
from app.schemas.retrieval import RerankComparison, RetrievedPassage

_WORD_RE = re.compile(r"[a-zA-Z0-9]+")
_LEGAL_REF_RE = re.compile(r"\b(?:Section\s+\d+(?:\([0-9A-Za-z]+\))?|Article\s+\d+|Rs\.?\s*[\d,]+)\b", re.IGNORECASE)


def _tokens(text: str) -> Set[str]:
    return {w for w in _WORD_RE.findall(text.lower()) if len(w) > 2}


class BaseReranker(ABC):
    name: str

    @abstractmethod
    def rerank(self, query: str, passages: List[RetrievedPassage], top_k: int = 5) -> List[RetrievedPassage]:
        raise NotImplementedError


class HeuristicCrossReranker(BaseReranker):
    """Deterministic CPU-friendly passage reranker combining query coverage, exact phrases, and legal refs."""

    name = "heuristic_cross_reranker"

    def rerank(self, query: str, passages: List[RetrievedPassage], top_k: int = 5) -> List[RetrievedPassage]:
        if not passages:
            return []

        q_tokens = _tokens(query)
        q_refs = {m.group(0).lower() for m in _LEGAL_REF_RE.finditer(query)}
        q_lower = query.lower()

        scored: List[RetrievedPassage] = []
        for p in passages:
            p_tokens = _tokens(p.original_text)
            overlap = len(q_tokens & p_tokens) / max(1, len(q_tokens))

            # Intent-aware section bonuses
            section_bonus = 0.0
            if any(k in q_lower for k in ("order", "decide", "decision", "pay", "refund", "compensation")) and p.section_type == "final_order":
                section_bonus += 0.25
            if any(k in q_lower for k in ("deadline", "date", "when", "before", "hearing")) and p.section_type in ("important_dates", "final_order"):
                section_bonus += 0.22
            if any(k in q_lower for k in ("fact", "happened", "purchased", "deposit")) and p.section_type == "facts":
                section_bonus += 0.20
            if any(k in q_lower for k in ("section", "act", "law", "limitation")) and p.section_type == "relevant_laws":
                section_bonus += 0.22

            p_refs = {m.group(0).lower() for m in _LEGAL_REF_RE.finditer(p.original_text)}
            ref_bonus = 0.30 if (q_refs and (q_refs & p_refs)) else 0.0

            rerank_score = round(0.45 * overlap + 0.30 * p.fused_score + section_bonus + ref_bonus, 4)
            scored.append(p.model_copy(update={"rerank_score": rerank_score}))

        scored.sort(key=lambda x: x.rerank_score, reverse=True)
        return scored[:top_k]


class CrossEncoderReranker(BaseReranker):
    """SentenceTransformers CrossEncoder reranker with heuristic fallback if unavailable."""

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2") -> None:
        self.name = model_name
        self._fallback = HeuristicCrossReranker()
        self._model = None
        try:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(model_name, device="cpu")
        except Exception:
            self._model = None

    def rerank(self, query: str, passages: List[RetrievedPassage], top_k: int = 5) -> List[RetrievedPassage]:
        if not passages:
            return []
        if self._model is None:
            return self._fallback.rerank(query, passages, top_k=top_k)

        pairs = [(query, p.original_text) for p in passages]
        scores = self._model.predict(pairs)
        scored = [
            p.model_copy(update={"rerank_score": round(float(sc), 4)})
            for p, sc in zip(passages, scores)
        ]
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
    if settings.reranker_provider == "cross_encoder":
        return CrossEncoderReranker(settings.reranker_model)
    return HeuristicCrossReranker()
