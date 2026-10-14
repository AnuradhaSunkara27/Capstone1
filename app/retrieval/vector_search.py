"""Dense vector retrieval engine using Pinecone or Local Vector Store."""

import logging
from typing import Any, Dict, List, Optional

from app.config import settings
from app.models import RetrievedChunk
from app.retrieval.embeddings import BaseEmbeddings, get_embedding_provider
from app.storage.pinecone import BaseVectorStore, get_vector_store

logger = logging.getLogger(__name__)


class VectorRetriever:
    """Executes dense semantic similarity search."""

    def __init__(
        self,
        vector_store: Optional[BaseVectorStore] = None,
        embedding_provider: Optional[BaseEmbeddings] = None,
    ):
        self.vector_store = vector_store or get_vector_store()
        self.embeddings = embedding_provider or get_embedding_provider()

    def search(
        self,
        query: str,
        top_k: int = 10,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        """Embeds search query and retrieves top-k semantic matches."""
        query_embedding = self.embeddings.embed_query(query)

        filter_metadata: Optional[Dict[str, Any]] = None
        if document_ids:
            filter_metadata = {"document_id": document_ids}

        results = self.vector_store.query(
            query_embedding=query_embedding,
            top_k=top_k,
            filter_metadata=filter_metadata,
        )

        logger.debug(f"Vector search returned {len(results)} chunks for query: '{query[:40]}...'")
        return results
