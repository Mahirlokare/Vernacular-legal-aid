"""Embedding providers for multilingual legal retrieval."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from abc import ABC, abstractmethod
from typing import List, Optional

from app.config import get_settings

_emb_logger = logging.getLogger("vernacular_legal_aid.embeddings")
_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0900-\u0D7F]+")


class BaseEmbeddingProvider(ABC):
    dimension: int
    provider_name: str
    is_degraded: bool = False
    degraded_reason: Optional[str] = None

    @abstractmethod
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        raise NotImplementedError

    @abstractmethod
    def embed_query(self, text: str) -> List[float]:
        raise NotImplementedError


class LocalLightweightEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic 768-dim feature-hashed word + char n-gram embedding provider for offline/CPU mode."""

    dimension = 768
    provider_name = "local_lightweight_768d"

    def __init__(self, degraded_reason: Optional[str] = None) -> None:
        self.is_degraded = degraded_reason is not None
        self.degraded_reason = degraded_reason

    def _embed_one(self, text: str) -> List[float]:
        vec = [0.0] * self.dimension
        tokens = _TOKEN_RE.findall((text or "").lower())
        if not tokens:
            return vec

        for tok in tokens:
            h = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest(), "little")
            idx = h % self.dimension
            sign = 1.0 if (h >> 8) & 1 == 0 else -1.0
            vec[idx] += sign * 1.5

            # Character 3-grams for morphological / multilingual robustness
            padded = f"<{tok}>"
            for i in range(max(0, len(padded) - 2)):
                gram = padded[i : i + 3]
                gh = int.from_bytes(hashlib.blake2b(gram.encode("utf-8"), digest_size=4).digest(), "little")
                g_idx = gh % self.dimension
                g_sign = 1.0 if (gh >> 8) & 1 == 0 else -1.0
                vec[g_idx] += g_sign * 0.4

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [round(v / norm, 6) for v in vec]
        return vec

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        return self._embed_one(text)


class SentenceTransformerEmbeddingProvider(BaseEmbeddingProvider):
    """HuggingFace SentenceTransformers provider (intfloat/multilingual-e5-base or BAAI/bge-m3)."""

    def __init__(self, model_name: str = "intfloat/multilingual-e5-base") -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.provider_name = model_name
        self.is_degraded = False
        self.degraded_reason = None
        self._model = SentenceTransformer(model_name, device="cpu")
        self.dimension = int(self._model.get_sentence_embedding_dimension() or 768)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        prefixed = [f"passage: {t}" if "e5" in self.model_name.lower() else t for t in texts]
        vectors = self._model.encode(prefixed, normalize_embeddings=True)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> List[float]:
        prefixed = f"query: {text}" if "e5" in self.model_name.lower() else text
        vector = self._model.encode([prefixed], normalize_embeddings=True)[0]
        return vector.tolist()


_CACHED_PROVIDER: BaseEmbeddingProvider | None = None


def reset_embedding_provider_cache() -> None:
    global _CACHED_PROVIDER
    _CACHED_PROVIDER = None


def get_embedding_provider() -> BaseEmbeddingProvider:
    global _CACHED_PROVIDER
    if _CACHED_PROVIDER is not None:
        return _CACHED_PROVIDER

    settings = get_settings()
    if settings.embedding_provider.strip().lower() == "sentence_transformers":
        try:
            _CACHED_PROVIDER = SentenceTransformerEmbeddingProvider(settings.embedding_model)
            return _CACHED_PROVIDER
        except Exception as exc:
            reason = f"sentence_transformers ({settings.embedding_model}) failed to load: {type(exc).__name__}"
            _emb_logger.warning("embedding_provider_degraded reason=%s", reason)
            if settings.strict_provider_errors:
                raise RuntimeError(reason) from exc
            _CACHED_PROVIDER = LocalLightweightEmbeddingProvider(degraded_reason=reason)
            return _CACHED_PROVIDER

    _CACHED_PROVIDER = LocalLightweightEmbeddingProvider()
    return _CACHED_PROVIDER
