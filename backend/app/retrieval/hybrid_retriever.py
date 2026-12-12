"""Hybrid retrieval combining Qdrant dense vectors, Unicode BM25 keyword search, legal reference matching, and reranking."""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from rank_bm25 import BM25Okapi

from app.retrieval.qdrant_store import EXTERNAL_SOURCES_COLLECTION, QdrantStore
from app.retrieval.reranker import BaseReranker, compare_before_after, get_reranker
from app.schemas.retrieval import RetrievalQuery, RetrievalResult, RetrievedPassage

_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u0D7F]+")
_LEGAL_REF_RE = re.compile(
    r"\b(?:(?:Section|Sec\.|Article|Art\.|Order|Rule)\s+\d+(?:\([0-9A-Za-z]+\))*|"
    r"[A-Z][A-Za-z0-9,\s&()-]+Act(?:,\s*\d{4})?|"
    r"Rs\.?\s*[\d,]+(?:\.\d+)?|₹\s*[\d,]+(?:\.\d+)?)\b",
    re.IGNORECASE,
)

_STOPWORDS = {
    "what", "when", "where", "which", "who", "whom", "whose", "how", "the",
    "is", "are", "was", "were", "did", "does", "do", "for", "from", "with",
    "that", "this", "and", "or", "in", "on", "to", "of", "by", "about",
    "there", "any", "please", "tell", "give", "find",
}
_GENERIC_LEGAL_BOILERPLATE = {"court", "commission", "document", "case", "order", "party", "parties", "law", "act"}


def _tokenize(text: str) -> List[str]:
    return [w for w in _TOKEN_RE.findall((text or "").lower()) if len(w) > 1 and w not in _STOPWORDS]


class HybridRetriever:
    """Combines semantic search, Unicode BM25 lexical search, generalized legal-reference matching, and metadata filtering."""

    def __init__(
        self,
        store: Optional[QdrantStore] = None,
        reranker: Optional[BaseReranker] = None,
        min_evidence_overlap: float = 0.08,
    ) -> None:
        self.store = store or QdrantStore()
        self.reranker = reranker or get_reranker()
        self.min_evidence_overlap = min_evidence_overlap

    def _bm25_rank(self, query: str, corpus: List[RetrievedPassage]) -> Dict[str, float]:
        if not corpus:
            return {}
        tokenized_docs = [_tokenize(p.original_text) for p in corpus]
        q_tokens = _tokenize(query)
        if not q_tokens or all(not d for d in tokenized_docs):
            return {}
        bm25 = BM25Okapi(tokenized_docs)
        raw_scores = bm25.get_scores(q_tokens)
        max_s = max((float(s) for s in raw_scores), default=0.0)
        if max_s <= 0:
            return {p.chunk_id: 0.0 for p in corpus}
        return {p.chunk_id: round(float(s) / max_s, 4) for p, s in zip(corpus, raw_scores)}

    @staticmethod
    def _legal_ref_scores(query: str, corpus: List[RetrievedPassage]) -> Dict[str, float]:
        q_refs = {m.group(0).lower().strip() for m in _LEGAL_REF_RE.finditer(query)}
        if not q_refs:
            return {}
        scores: Dict[str, float] = {}
        for p in corpus:
            p_text_lower = p.original_text.lower()
            hits = sum(1 for ref in q_refs if ref in p_text_lower)
            if hits:
                scores[p.chunk_id] = round(min(1.0, hits / len(q_refs)), 4)
        return scores

    def _fuse_and_rank(
        self,
        query: str,
        semantic_hits: List[RetrievedPassage],
        corpus: List[RetrievedPassage],
        top_k: int,
    ) -> List[RetrievedPassage]:
        if not corpus:
            return []

        bm25_map = self._bm25_rank(query, corpus)
        ref_map = self._legal_ref_scores(query, corpus)

        sem_sorted = sorted(semantic_hits, key=lambda x: x.semantic_score, reverse=True)
        sem_rank = {p.chunk_id: idx + 1 for idx, p in enumerate(sem_sorted)}
        sem_score_map = {p.chunk_id: p.semantic_score for p in sem_sorted}

        kw_sorted = sorted(corpus, key=lambda x: bm25_map.get(x.chunk_id, 0.0), reverse=True)
        kw_rank = {p.chunk_id: idx + 1 for idx, p in enumerate(kw_sorted) if bm25_map.get(p.chunk_id, 0.0) > 0}

        fused: List[RetrievedPassage] = []
        k_rrf = 30.0
        for p in corpus:
            cid = p.chunk_id
            s_score = sem_score_map.get(cid, 0.0)
            k_score = bm25_map.get(cid, 0.0)
            l_score = ref_map.get(cid, 0.0)

            rrf = 0.0
            if cid in sem_rank:
                rrf += 1.0 / (k_rrf + sem_rank[cid])
            if cid in kw_rank:
                rrf += 1.2 / (k_rrf + kw_rank[cid])
            rrf += 0.04 * l_score + 0.02 * s_score + 0.02 * k_score

            fused.append(
                p.model_copy(
                    update={
                        "semantic_score": s_score,
                        "keyword_score": k_score,
                        "legal_ref_score": l_score,
                        "fused_score": round(rrf, 5),
                    }
                )
            )

        fused.sort(key=lambda x: x.fused_score, reverse=True)
        return fused[: max(top_k * 2, top_k)]

    def _check_evidence_sufficiency(self, query: str, passages: List[RetrievedPassage]) -> bool:
        if not passages:
            return False
        q_tokens = set(_tokenize(query))
        if not q_tokens:
            return bool(passages)

        specific_q = {t for t in q_tokens if t not in _GENERIC_LEGAL_BOILERPLATE} or q_tokens
        best_overlap = 0.0
        best_specific_hits = 0
        has_legal_ref_hit = any(p.legal_ref_score > 0 for p in passages[:3])

        for p in passages[:3]:
            p_tokens = set(_tokenize(p.original_text))
            overlap = len(q_tokens & p_tokens) / len(q_tokens)
            spec_hits = len(specific_q & p_tokens)
            best_overlap = max(best_overlap, overlap)
            best_specific_hits = max(best_specific_hits, spec_hits)

        if has_legal_ref_hit:
            return True
        if best_specific_hits == 0 and any(t not in _GENERIC_LEGAL_BOILERPLATE for t in q_tokens):
            return False
        return best_overlap >= self.min_evidence_overlap

    def retrieve(self, rq: RetrievalQuery) -> RetrievalResult:
        user_corpus = self.store.fetch_user_passages(
            owner_id=rq.owner_id,
            document_ids=rq.document_ids or None,
            section_types=rq.section_types or None,
        )
        user_sem = (
            self.store.search_semantic(
                collection_name="user_documents",
                query=rq.query,
                limit=max(rq.top_k * 3, 10),
                owner_id=rq.owner_id,
                document_ids=rq.document_ids or None,
                section_types=rq.section_types or None,
            )
            if user_corpus
            else []
        )
        fused_user = self._fuse_and_rank(rq.query, user_sem, user_corpus, top_k=rq.top_k)
        reranked_user = self.reranker.rerank(rq.query, fused_user, top_k=rq.top_k)
        comparison = compare_before_after(rq.query, fused_user, reranked_user) if fused_user else None

        external_passages: List[RetrievedPassage] = []
        if rq.include_external_sources:
            ext_corpus = self.store.fetch_external_passages()
            if ext_corpus:
                extra_terms = " ".join(
                    m.group(0)
                    for p in reranked_user[:2]
                    for m in _LEGAL_REF_RE.finditer(p.original_text)
                )
                ext_query = f"{rq.query} {extra_terms}".strip()
                ext_sem = self.store.search_semantic(
                    collection_name=EXTERNAL_SOURCES_COLLECTION,
                    query=ext_query,
                    limit=5,
                )
                fused_ext = self._fuse_and_rank(ext_query, ext_sem, ext_corpus, top_k=3)
                reranked_ext = self.reranker.rerank(ext_query, fused_ext, top_k=3)
                q_and_cit_tokens = set(_tokenize(ext_query))
                external_passages = [
                    ep
                    for ep in reranked_ext
                    if ep.legal_ref_score > 0
                    or (q_and_cit_tokens and len(q_and_cit_tokens & set(_tokenize(ep.original_text))) >= 2)
                ]

        has_user_ev = self._check_evidence_sufficiency(rq.query, reranked_user)
        has_ext_ev = self._check_evidence_sufficiency(rq.query, external_passages)

        return RetrievalResult(
            query=rq.query,
            user_passages=reranked_user if has_user_ev else [],
            external_passages=external_passages if has_ext_ev else [],
            has_sufficient_evidence=(has_user_ev or has_ext_ev),
            comparison=comparison,
        )
