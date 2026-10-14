"""Knowledge graph retrieval engine querying Neo4j or Local Graph Store."""

import logging
from typing import List, Optional

from app.ingestion.entity_extractor import EntityExtractor, get_entity_extractor
from app.models import Chunk, RetrievedChunk
from app.storage.neo4j import BaseGraphStore, get_graph_store

logger = logging.getLogger(__name__)


class GraphRetriever:
    """Retrieves chunks by matching extracted query entities across graph relationships."""

    def __init__(
        self,
        graph_store: Optional[BaseGraphStore] = None,
        entity_extractor: Optional[EntityExtractor] = None,
    ):
        self.graph_store = graph_store or get_graph_store()
        self.entity_extractor = entity_extractor or get_entity_extractor()

    def search(
        self,
        query: str,
        top_k: int = 10,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        """Extracts entities from user question and traverses the knowledge graph."""
        # Create a mock chunk from query to extract entities
        dummy_chunk = Chunk(
            chunk_id="query",
            text=query,
        )
        extracted = self.entity_extractor.extract_from_chunk(dummy_chunk)
        query_entity_names = [e.name for e in extracted.entities]

        if not query_entity_names:
            # Fallback: extract capitalized tokens or domain terms from query
            words = [w.strip() for w in query.split() if len(w) > 3 and w[0].isupper()]
            query_entity_names = words

        if not query_entity_names:
            logger.debug(f"Graph search: No entities identified in query '{query}'")
            return []

        results = self.graph_store.find_chunks_by_entities(
            entity_names=query_entity_names,
            top_k=top_k,
            document_ids=document_ids,
        )

        logger.debug(
            f"Graph search returned {len(results)} chunks for entities {query_entity_names}"
        )
        return results
