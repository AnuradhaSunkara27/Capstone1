"""Pinecone Vector Database abstraction and thread-safe Local Vector Store fallback.

Supports vector upsert, vector similarity query with metadata filtering,
and document-level index deletion.
"""

import json
import logging
import math
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import settings
from app.models import Chunk, RetrievedChunk

logger = logging.getLogger(__name__)


def cosine_similarity(v1: List[float], v2: List[float]) -> float:
    """Computes cosine similarity between two float vectors."""
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot_product = sum(a * b for a, b in zip(v1, v2))
    norm_a = math.sqrt(sum(a * a for a in v1))
    norm_b = math.sqrt(sum(b * b for b in v2))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot_product / (norm_a * norm_b)


class BaseVectorStore(ABC):
    """Abstract interface for vector indexing and similarity retrieval."""

    @abstractmethod
    def upsert_chunks(self, chunks: List[Chunk], namespace: Optional[str] = None) -> int:
        """Upserts a list of chunks with their dense embeddings and metadata."""
        pass

    @abstractmethod
    def query(
        self,
        query_embedding: List[float],
        top_k: int = 5,
        filter_metadata: Optional[Dict[str, Any]] = None,
        namespace: Optional[str] = None,
    ) -> List[RetrievedChunk]:
        """Queries the vector index by embedding vector with optional metadata filtering."""
        pass

    @abstractmethod
    def delete_by_document(self, document_id: str, namespace: Optional[str] = None) -> int:
        """Deletes all vector records belonging to a document_id."""
        pass

    @abstractmethod
    def get_all_chunks(self, document_id: Optional[str] = None) -> List[Chunk]:
        """Returns all chunks in storage (useful for BM25 indexing and testing)."""
        pass

    @abstractmethod
    def health_check(self) -> bool:
        """Checks connectivity to the vector database."""
        pass


class LocalVectorStore(BaseVectorStore):
    """Local, in-memory, thread-safe vector database with optional JSON persistence."""

    def __init__(self, persistence_file: Optional[str] = None):
        self.persistence_file = Path(persistence_file or settings.LOCAL_VECTOR_FILE).resolve()
        self.persistence_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # Storage format: { namespace: { chunk_id: { "embedding": [...], "metadata": {...}, "text": "..." } } }
        self._records: Dict[str, Dict[str, Dict[str, Any]]] = {"default": {}}
        self._load()
        logger.info(f"Initialized LocalVectorStore at {self.persistence_file}")

    def _load(self):
        with self._lock:
            if self.persistence_file.exists():
                try:
                    with open(self.persistence_file, "r", encoding="utf-8") as f:
                        self._records = json.load(f)
                except Exception as e:
                    logger.warning(f"Failed to read local vector file: {e}")
                    self._records = {"default": {}}
            else:
                self._records = {"default": {}}

    def _persist(self):
        temp_file = self.persistence_file.with_suffix(f"{self.persistence_file.suffix}.tmp")
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(self._records, f, indent=2)
        temp_file.replace(self.persistence_file)

    def upsert_chunks(self, chunks: List[Chunk], namespace: Optional[str] = None) -> int:
        ns = namespace or settings.PINECONE_NAMESPACE or "default"
        with self._lock:
            if ns not in self._records:
                self._records[ns] = {}

            count = 0
            for chunk in chunks:
                if chunk.embedding is None:
                    continue
                record = {
                    "chunk_id": chunk.chunk_id,
                    "text": chunk.text,
                    "embedding": chunk.embedding,
                    "metadata": chunk.metadata.model_dump(),
                    "entities": chunk.entities,
                }
                self._records[ns][chunk.chunk_id] = record
                count += 1

            self._persist()
            logger.debug(f"Upserted {count} chunks into LocalVectorStore namespace '{ns}'")
            return count

    def query(
        self,
        query_embedding: List[float],
        top_k: int = 5,
        filter_metadata: Optional[Dict[str, Any]] = None,
        namespace: Optional[str] = None,
    ) -> List[RetrievedChunk]:
        ns = namespace or settings.PINECONE_NAMESPACE or "default"
        with self._lock:
            ns_records = self._records.get(ns, {})
            scored: List[tuple[float, Dict[str, Any]]] = []

            for chunk_id, record in ns_records.items():
                meta = record.get("metadata", {})

                # Apply metadata filtering (e.g. document_id)
                if filter_metadata:
                    match = True
                    for k, v in filter_metadata.items():
                        if k == "document_id" and isinstance(v, list):
                            if meta.get("document_id") not in v:
                                match = False
                                break
                        elif meta.get(k) != v:
                            match = False
                            break
                    if not match:
                        continue

                sim = cosine_similarity(query_embedding, record["embedding"])
                scored.append((sim, record))

            # Sort descending by cosine similarity
            scored.sort(key=lambda x: x[0], reverse=True)

            results: List[RetrievedChunk] = []
            for sim, record in scored[:top_k]:
                meta = record.get("metadata", {})
                results.append(
                    RetrievedChunk(
                        chunk_id=record["chunk_id"],
                        document_id=meta.get("document_id", "unknown"),
                        document_name=meta.get("document_name", "unknown"),
                        page_number=meta.get("page_number", 1),
                        section=meta.get("section", "General"),
                        text=record["text"],
                        score=float(sim),
                        source_engine="vector",
                        entities=record.get("entities", []),
                        source=meta.get("source", ""),
                    )
                )
            return results

    def delete_by_document(self, document_id: str, namespace: Optional[str] = None) -> int:
        ns = namespace or settings.PINECONE_NAMESPACE or "default"
        with self._lock:
            ns_records = self._records.get(ns, {})
            to_delete = [
                cid for cid, r in ns_records.items()
                if r.get("metadata", {}).get("document_id") == document_id
            ]
            for cid in to_delete:
                del ns_records[cid]
            self._persist()
            logger.info(f"Deleted {len(to_delete)} chunks for document {document_id} from LocalVectorStore")
            return len(to_delete)

    def get_all_chunks(self, document_id: Optional[str] = None) -> List[Chunk]:
        with self._lock:
            chunks = []
            for ns_records in self._records.values():
                for r in ns_records.values():
                    meta = r.get("metadata", {})
                    if document_id and meta.get("document_id") != document_id:
                        continue
                    chunks.append(
                        Chunk(
                            chunk_id=r["chunk_id"],
                            text=r["text"],
                            metadata=meta,
                            embedding=r.get("embedding"),
                            entities=r.get("entities", []),
                        )
                    )
            return chunks

    def health_check(self) -> bool:
        return self.persistence_file.parent.exists()


class PineconeVectorStore(BaseVectorStore):
    """Production Pinecone vector store driver."""

    def __init__(self, api_key: Optional[str] = None, index_name: Optional[str] = None):
        from pinecone import Pinecone

        self.api_key = api_key or settings.PINECONE_API_KEY
        self.index_name = index_name or settings.PINECONE_INDEX

        if not self.api_key:
            raise ValueError("Pinecone API key must be provided when USE_LOCAL_VECTOR_STORE=false.")

        self.pc = Pinecone(api_key=self.api_key)
        self.index = self.pc.Index(self.index_name)
        logger.info(f"Initialized PineconeVectorStore for index: {self.index_name}")

    def upsert_chunks(self, chunks: List[Chunk], namespace: Optional[str] = None) -> int:
        ns = namespace or settings.PINECONE_NAMESPACE
        vectors = []
        for chunk in chunks:
            if chunk.embedding is None:
                continue
            meta = chunk.metadata.model_dump()
            meta["text"] = chunk.text
            meta["entities"] = chunk.entities
            vectors.append({
                "id": chunk.chunk_id,
                "values": chunk.embedding,
                "metadata": meta,
            })

        # Batch upsert (max 100 per batch)
        batch_size = 100
        for i in range(0, len(vectors), batch_size):
            batch = vectors[i:i + batch_size]
            self.index.upsert(vectors=batch, namespace=ns)

        return len(vectors)

    def query(
        self,
        query_embedding: List[float],
        top_k: int = 5,
        filter_metadata: Optional[Dict[str, Any]] = None,
        namespace: Optional[str] = None,
    ) -> List[RetrievedChunk]:
        ns = namespace or settings.PINECONE_NAMESPACE
        pinecone_filter = {}
        if filter_metadata:
            for k, v in filter_metadata.items():
                if k == "document_id" and isinstance(v, list):
                    pinecone_filter["document_id"] = {"$in": v}
                else:
                    pinecone_filter[k] = {"$eq": v}

        resp = self.index.query(
            vector=query_embedding,
            top_k=top_k,
            include_metadata=True,
            filter=pinecone_filter if pinecone_filter else None,
            namespace=ns,
        )

        results = []
        for match in resp.get("matches", []):
            meta = match.get("metadata", {})
            results.append(
                RetrievedChunk(
                    chunk_id=match["id"],
                    document_id=meta.get("document_id", "unknown"),
                    document_name=meta.get("document_name", "unknown"),
                    page_number=int(meta.get("page_number", 1)),
                    section=meta.get("section", "General"),
                    text=meta.get("text", ""),
                    score=float(match.get("score", 0.0)),
                    source_engine="vector",
                    entities=meta.get("entities", []),
                    source=meta.get("source", ""),
                )
            )
        return results

    def delete_by_document(self, document_id: str, namespace: Optional[str] = None) -> int:
        ns = namespace or settings.PINECONE_NAMESPACE
        self.index.delete(filter={"document_id": {"$eq": document_id}}, namespace=ns)
        return 1

    def get_all_chunks(self, document_id: Optional[str] = None) -> List[Chunk]:
        # Pinecone does not provide simple full scan without pagination / fetch;
        # in production, chunk text is typically cached or retrieved via ID.
        return []

    def health_check(self) -> bool:
        try:
            stats = self.index.describe_index_stats()
            return stats is not None
        except Exception as e:
            logger.warning(f"Pinecone health check failed: {e}")
            return False


_vector_store_instance: Optional[BaseVectorStore] = None
_vector_store_lock = threading.Lock()


def get_vector_store() -> BaseVectorStore:
    """Factory creating singleton vector store based on configuration."""
    global _vector_store_instance
    with _vector_store_lock:
        if _vector_store_instance is None:
            if settings.USE_LOCAL_VECTOR_STORE or not settings.PINECONE_API_KEY:
                _vector_store_instance = LocalVectorStore()
            else:
                _vector_store_instance = PineconeVectorStore()
        return _vector_store_instance
