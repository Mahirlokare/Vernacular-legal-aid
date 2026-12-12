"""Qdrant vector store with strict separation between user documents and verified external sources."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.config import get_settings
from app.retrieval.embeddings import BaseEmbeddingProvider, get_embedding_provider
from app.schemas.chunk import LegalChunk
from app.schemas.retrieval import RetrievedPassage

USER_DOCS_COLLECTION = "user_documents"
EXTERNAL_SOURCES_COLLECTION = "external_legal_sources"

_LOCAL_CLIENTS: Dict[str, QdrantClient] = {}


def _point_uuid(key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


class QdrantStore:
    """Manages two isolated Qdrant collections: user_documents and external_legal_sources."""

    def __init__(
        self,
        client: Optional[QdrantClient] = None,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        local_path: Optional[Path] = None,
    ) -> None:
        self.embeddings = embedding_provider or get_embedding_provider()
        if client is not None:
            self.client = client
        else:
            settings = get_settings()
            if settings.qdrant_mode == "remote":
                self.client = QdrantClient(
                    url=settings.qdrant_url,
                    api_key=settings.qdrant_api_key or None,
                )
            else:
                target = str((local_path or settings.qdrant_local_path).resolve())
                if target not in _LOCAL_CLIENTS:
                    Path(target).mkdir(parents=True, exist_ok=True)
                    _LOCAL_CLIENTS[target] = QdrantClient(path=target)
                self.client = _LOCAL_CLIENTS[target]

        self.ensure_collections()

    def ensure_collections(self) -> None:
        existing = {c.name for c in self.client.get_collections().collections}
        for name in (USER_DOCS_COLLECTION, EXTERNAL_SOURCES_COLLECTION):
            if name not in existing:
                self.client.create_collection(
                    collection_name=name,
                    vectors_config=VectorParams(
                        size=self.embeddings.dimension,
                        distance=Distance.COSINE,
                    ),
                )
            else:
                info = self.client.get_collection(name)
                vectors_cfg = getattr(info.config.params, "vectors", None)
                existing_dim = getattr(vectors_cfg, "size", None)
                if existing_dim is not None and int(existing_dim) != int(self.embeddings.dimension):
                    raise RuntimeError(
                        f"Qdrant collection '{name}' dimension ({existing_dim}) mismatches active "
                        f"embedding provider '{self.embeddings.provider_name}' ({self.embeddings.dimension}). "
                        "Run scripts/reset_index.py to rebuild collections for the new embedding dimension."
                    )

    def reset_collections(self, include_user_docs: bool = True, include_external: bool = True) -> None:
        targets = []
        if include_user_docs:
            targets.append(USER_DOCS_COLLECTION)
        if include_external:
            targets.append(EXTERNAL_SOURCES_COLLECTION)
        existing = {c.name for c in self.client.get_collections().collections}
        for name in targets:
            if name in existing:
                self.client.delete_collection(name)
        self.ensure_collections()

    def index_user_chunks(self, chunks: List[LegalChunk], owner_id: str) -> int:
        if not chunks:
            return 0
        vectors = self.embeddings.embed_documents([c.original_text for c in chunks])
        points: List[PointStruct] = []
        for chunk, vec in zip(chunks, vectors):
            meta = chunk.metadata
            payload = {
                "document_id": meta.document_id,
                "owner_id": owner_id,
                "chunk_id": chunk.chunk_id,
                "page_number": meta.primary_page,
                "page_numbers": meta.page_numbers,
                "paragraph_id": meta.primary_paragraph_id,
                "paragraph_ids": meta.paragraph_ids,
                "paragraph_spans": [sp.model_dump() for sp in meta.paragraph_spans],
                "section_heading": meta.section_heading,
                "section_type": meta.section_type.value,
                "original_text": chunk.original_text,
                "document_type": meta.document_type,
                "source_url": meta.source_url,
                "language": meta.language,
                "legal_citations": meta.legal_citations,
                "embedding_provider": self.embeddings.provider_name,
                "source_type": "user_document",
            }
            points.append(
                PointStruct(
                    id=_point_uuid(f"{owner_id}:{chunk.chunk_id}"),
                    vector=vec,
                    payload=payload,
                )
            )
        self.client.upsert(collection_name=USER_DOCS_COLLECTION, points=points)
        return len(points)

    def index_external_records(self, records: List[Dict[str, str]]) -> int:
        """Index verified external legal provisions (India Code, NALSA) in a separate collection."""
        if not records:
            return 0
        texts = [r["original_text"] for r in records]
        vectors = self.embeddings.embed_documents(texts)
        points: List[PointStruct] = []
        for rec, vec in zip(records, vectors):
            para_id = rec.get("paragraph_id", rec["chunk_id"])
            page_num = int(rec.get("page_number", 1))
            sec_type = rec.get("section_type", "relevant_laws")
            payload = {
                "document_id": rec["document_id"],
                "owner_id": "public_verified",
                "chunk_id": rec["chunk_id"],
                "page_number": page_num,
                "paragraph_id": para_id,
                "paragraph_spans": [
                    {
                        "paragraph_id": para_id,
                        "page_number": page_num,
                        "text": rec["original_text"],
                        "section_type": sec_type,
                    }
                ],
                "section_heading": rec.get("section_heading"),
                "section_type": sec_type,
                "original_text": rec["original_text"],
                "document_type": rec.get("document_type", "statute"),
                "source_url": rec.get("source_url", "https://www.indiacode.nic.in"),
                "language": rec.get("language", "en"),
                "legal_citations": rec.get("legal_citations", []),
                "embedding_provider": self.embeddings.provider_name,
                "source_type": "external_legal_source",
            }
            points.append(
                PointStruct(
                    id=_point_uuid(f"external:{rec['chunk_id']}"),
                    vector=vec,
                    payload=payload,
                )
            )
        self.client.upsert(collection_name=EXTERNAL_SOURCES_COLLECTION, points=points)
        return len(points)

    def delete_user_document(self, document_id: str, owner_id: str) -> None:
        flt = Filter(
            must=[
                FieldCondition(key="document_id", match=MatchValue(value=document_id)),
                FieldCondition(key="owner_id", match=MatchValue(value=owner_id)),
            ]
        )
        self.client.delete(collection_name=USER_DOCS_COLLECTION, points_selector=flt)

    def _scroll_all(self, collection_name: str, scroll_filter: Optional[Filter] = None, batch_size: int = 250) -> List[RetrievedPassage]:
        passages: List[RetrievedPassage] = []
        offset = None
        while True:
            records, next_offset = self.client.scroll(
                collection_name=collection_name,
                scroll_filter=scroll_filter,
                limit=batch_size,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            for r in records:
                passages.append(self._payload_to_passage(r.payload or {}))
            if next_offset is None or not records:
                break
            offset = next_offset
        return passages

    def fetch_user_passages(
        self,
        owner_id: str,
        document_ids: Optional[List[str]] = None,
        section_types: Optional[List[str]] = None,
    ) -> List[RetrievedPassage]:
        must = [FieldCondition(key="owner_id", match=MatchValue(value=owner_id))]
        if document_ids:
            must.append(FieldCondition(key="document_id", match=MatchAny(any=document_ids)))
        if section_types:
            must.append(FieldCondition(key="section_type", match=MatchAny(any=section_types)))
        return self._scroll_all(USER_DOCS_COLLECTION, scroll_filter=Filter(must=must))

    def fetch_external_passages(self) -> List[RetrievedPassage]:
        return self._scroll_all(EXTERNAL_SOURCES_COLLECTION)

    def search_semantic(
        self,
        collection_name: str,
        query: str,
        limit: int = 10,
        owner_id: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        section_types: Optional[List[str]] = None,
    ) -> List[RetrievedPassage]:
        query_vec = self.embeddings.embed_query(query)
        must = []
        if owner_id is not None:
            must.append(FieldCondition(key="owner_id", match=MatchValue(value=owner_id)))
        if document_ids:
            must.append(FieldCondition(key="document_id", match=MatchAny(any=document_ids)))
        if section_types:
            must.append(FieldCondition(key="section_type", match=MatchAny(any=section_types)))

        flt = Filter(must=must) if must else None
        resp = self.client.query_points(
            collection_name=collection_name,
            query=query_vec,
            query_filter=flt,
            limit=limit,
            with_payload=True,
        )
        results: List[RetrievedPassage] = []
        for point in resp.points:
            passage = self._payload_to_passage(point.payload or {})
            passage.semantic_score = round(float(point.score or 0.0), 4)
            results.append(passage)
        return results

    @staticmethod
    def _payload_to_passage(payload: dict) -> RetrievedPassage:
        return RetrievedPassage(
            chunk_id=str(payload.get("chunk_id", "")),
            document_id=str(payload.get("document_id", "")),
            page_number=int(payload.get("page_number", 1)),
            paragraph_id=str(payload.get("paragraph_id", "")),
            paragraph_spans=list(payload.get("paragraph_spans") or []),
            section_heading=payload.get("section_heading"),
            section_type=str(payload.get("section_type", "unknown")),
            original_text=str(payload.get("original_text", "")),
            document_type=str(payload.get("document_type", "court_judgment")),
            source_url=str(payload.get("source_url", "")),
            language=str(payload.get("language", "en")),
            source_type=str(payload.get("source_type", "user_document")),
        )
