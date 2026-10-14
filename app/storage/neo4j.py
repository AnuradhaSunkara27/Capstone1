"""Neo4j Graph Database integration and thread-safe Local Graph Store fallback.

Models:
- Document
- Chunk
- Entity
- Section

Relationships:
- DOCUMENT_CONTAINS_CHUNK
- CHUNK_MENTIONS_ENTITY
- ENTITY_RELATED_TO_ENTITY
- DOCUMENT_HAS_SECTION
"""

import json
import logging
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.config import settings
from app.models import Chunk, Entity, ExtractedGraph, Relation, RetrievedChunk

logger = logging.getLogger(__name__)


class BaseGraphStore(ABC):
    """Abstract interface for knowledge graph operations."""

    @abstractmethod
    def index_document_graph(
        self,
        document_id: str,
        document_name: str,
        chunks: List[Chunk],
        graph: ExtractedGraph,
    ) -> int:
        """Indexes document, sections, chunks, entities, and relations into the graph."""
        pass

    @abstractmethod
    def find_chunks_by_entities(
        self,
        entity_names: List[str],
        top_k: int = 5,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        """Finds chunks mentioning or connected to the specified entities."""
        pass

    @abstractmethod
    def delete_document_graph(self, document_id: str) -> bool:
        """Deletes all nodes and relationships associated with a document_id."""
        pass

    @abstractmethod
    def get_related_entities(self, entity_name: str, depth: int = 1) -> List[Dict[str, Any]]:
        """Returns neighbor entities and relationship types for a given entity."""
        pass

    @abstractmethod
    def health_check(self) -> bool:
        """Checks connectivity to graph database."""
        pass


class LocalGraphStore(BaseGraphStore):
    """In-memory thread-safe knowledge graph with optional JSON persistence."""

    def __init__(self, persistence_file: Optional[str] = None):
        self.persistence_file = Path(persistence_file or settings.LOCAL_GRAPH_FILE).resolve()
        self.persistence_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # Nodes: { "node_id": { "label": ..., "properties": {...} } }
        self._nodes: Dict[str, Dict[str, Any]] = {}
        # Outgoing edges: { "source_id": [ {"target_id": ..., "type": ..., "properties": {...}} ] }
        self._edges: Dict[str, List[Dict[str, Any]]] = {}
        # Inverted index: entity_name.lower() -> list of chunk_ids
        self._entity_to_chunks: Dict[str, Set[str]] = {}
        self._chunk_data: Dict[str, Chunk] = {}
        self._load()
        logger.info(f"Initialized LocalGraphStore at {self.persistence_file}")

    def _load(self):
        with self._lock:
            if self.persistence_file.exists():
                try:
                    with open(self.persistence_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        self._nodes = data.get("nodes", {})
                        self._edges = data.get("edges", {})
                        raw_e2c = data.get("entity_to_chunks", {})
                        self._entity_to_chunks = {k: set(v) for k, v in raw_e2c.items()}
                        raw_chunks = data.get("chunks", {})
                        self._chunk_data = {k: Chunk(**v) for k, v in raw_chunks.items()}
                except Exception as e:
                    logger.warning(f"Failed to read local graph file: {e}")

    def _persist(self):
        temp_file = self.persistence_file.with_suffix(f"{self.persistence_file.suffix}.tmp")
        data = {
            "nodes": self._nodes,
            "edges": self._edges,
            "entity_to_chunks": {k: list(v) for k, v in self._entity_to_chunks.items()},
            "chunks": {k: v.model_dump() for k, v in self._chunk_data.items()},
        }
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        temp_file.replace(self.persistence_file)

    def index_document_graph(
        self,
        document_id: str,
        document_name: str,
        chunks: List[Chunk],
        graph: ExtractedGraph,
    ) -> int:
        with self._lock:
            # 1. Document node
            doc_node_id = f"doc:{document_id}"
            self._nodes[doc_node_id] = {
                "label": "Document",
                "properties": {"document_id": document_id, "name": document_name},
            }
            self._edges.setdefault(doc_node_id, [])

            sections_seen: Set[str] = set()

            # 2. Chunks and Sections
            for chunk in chunks:
                self._chunk_data[chunk.chunk_id] = chunk
                chunk_node_id = f"chunk:{chunk.chunk_id}"
                self._nodes[chunk_node_id] = {
                    "label": "Chunk",
                    "properties": {
                        "chunk_id": chunk.chunk_id,
                        "document_id": document_id,
                        "page_number": chunk.metadata.page_number,
                        "section": chunk.metadata.section,
                        "text": chunk.text,
                    },
                }
                self._edges.setdefault(chunk_node_id, [])

                # DOCUMENT_CONTAINS_CHUNK
                self._edges[doc_node_id].append({
                    "target_id": chunk_node_id,
                    "type": "DOCUMENT_CONTAINS_CHUNK",
                    "properties": {},
                })

                # DOCUMENT_HAS_SECTION
                section_name = chunk.metadata.section or "General"
                sec_node_id = f"sec:{document_id}:{section_name}"
                if section_name not in sections_seen:
                    sections_seen.add(section_name)
                    self._nodes[sec_node_id] = {
                        "label": "Section",
                        "properties": {"name": section_name, "document_id": document_id},
                    }
                    self._edges.setdefault(sec_node_id, [])
                    self._edges[doc_node_id].append({
                        "target_id": sec_node_id,
                        "type": "DOCUMENT_HAS_SECTION",
                        "properties": {},
                    })

            # 3. Entities
            for ent in graph.entities:
                ent_node_id = f"ent:{ent.name.strip().lower()}"
                if ent_node_id not in self._nodes:
                    self._nodes[ent_node_id] = {
                        "label": "Entity",
                        "properties": {
                            "name": ent.name,
                            "type": ent.type.value if hasattr(ent.type, "value") else str(ent.type),
                            "description": ent.description or "",
                        },
                    }
                    self._edges.setdefault(ent_node_id, [])

            # 4. Relations & Chunk mentions
            for chunk in chunks:
                chunk_node_id = f"chunk:{chunk.chunk_id}"
                for ent_name in chunk.entities:
                    ent_key = ent_name.strip().lower()
                    ent_node_id = f"ent:{ent_key}"
                    if ent_node_id in self._nodes:
                        # CHUNK_MENTIONS_ENTITY
                        self._edges[chunk_node_id].append({
                            "target_id": ent_node_id,
                            "type": "CHUNK_MENTIONS_ENTITY",
                            "properties": {},
                        })
                        self._entity_to_chunks.setdefault(ent_key, set()).add(chunk.chunk_id)

            for rel in graph.relations:
                s_id = f"ent:{rel.source_entity.strip().lower()}"
                t_id = f"ent:{rel.target_entity.strip().lower()}"
                if s_id in self._nodes and t_id in self._nodes:
                    self._edges[s_id].append({
                        "target_id": t_id,
                        "type": rel.relation_type,
                        "properties": {
                            "chunk_id": rel.chunk_id or "",
                            "document_id": rel.document_id or document_id,
                            "confidence": rel.confidence,
                        },
                    })

            self._persist()
            logger.info(
                f"LocalGraphStore: indexed {len(chunks)} chunks and {len(graph.entities)} entities for {document_id}"
            )
            return len(chunks)

    def find_chunks_by_entities(
        self,
        entity_names: List[str],
        top_k: int = 5,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        with self._lock:
            # Score each chunk by entity matches and graph degree
            chunk_scores: Dict[str, float] = {}

            for raw_name in entity_names:
                name_key = raw_name.strip().lower()
                matched_chunk_ids = self._entity_to_chunks.get(name_key, set())
                for cid in matched_chunk_ids:
                    chunk_scores[cid] = chunk_scores.get(cid, 0.0) + 1.0

                # 1-hop expansion: find related entities and boost chunks mentioning them
                ent_node_id = f"ent:{name_key}"
                for edge in self._edges.get(ent_node_id, []):
                    target_id = edge["target_id"]
                    if target_id.startswith("ent:"):
                        neighbor_name = target_id[4:]
                        for cid in self._entity_to_chunks.get(neighbor_name, set()):
                            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + 0.3

            if not chunk_scores:
                return []

            # Filter by document_ids if provided
            sorted_chunks = sorted(chunk_scores.items(), key=lambda x: x[1], reverse=True)
            max_score = max(chunk_scores.values()) or 1.0

            results: List[RetrievedChunk] = []
            for cid, raw_score in sorted_chunks:
                chunk = self._chunk_data.get(cid)
                if not chunk:
                    continue
                if document_ids and chunk.metadata.document_id not in document_ids:
                    continue

                # Normalized score between 0.0 and 1.0
                normalized = min(1.0, raw_score / max_score)
                results.append(
                    RetrievedChunk(
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.metadata.document_id,
                        document_name=chunk.metadata.document_name,
                        page_number=chunk.metadata.page_number,
                        section=chunk.metadata.section,
                        text=chunk.text,
                        score=normalized,
                        source_engine="graph",
                        entities=chunk.entities,
                        source=chunk.metadata.source,
                    )
                )
                if len(results) >= top_k:
                    break

            return results

    def delete_document_graph(self, document_id: str) -> bool:
        with self._lock:
            doc_node_id = f"doc:{document_id}"
            chunk_ids_to_remove: Set[str] = set()

            for chunk_id, chunk in list(self._chunk_data.items()):
                if chunk.metadata.document_id == document_id:
                    chunk_ids_to_remove.add(chunk_id)
                    del self._chunk_data[chunk_id]
                    self._nodes.pop(f"chunk:{chunk_id}", None)
                    self._edges.pop(f"chunk:{chunk_id}", None)

            self._nodes.pop(doc_node_id, None)
            self._edges.pop(doc_node_id, None)

            # Clean inverted index
            for name_key, c_set in list(self._entity_to_chunks.items()):
                c_set.difference_update(chunk_ids_to_remove)
                if not c_set:
                    del self._entity_to_chunks[name_key]

            self._persist()
            logger.info(f"Deleted graph data for document {document_id}")
            return True

    def get_related_entities(self, entity_name: str, depth: int = 1) -> List[Dict[str, Any]]:
        with self._lock:
            ent_node_id = f"ent:{entity_name.strip().lower()}"
            results = []
            for edge in self._edges.get(ent_node_id, []):
                t_id = edge["target_id"]
                target_node = self._nodes.get(t_id, {})
                results.append({
                    "relationship": edge["type"],
                    "target_entity": target_node.get("properties", {}).get("name", t_id),
                    "target_type": target_node.get("properties", {}).get("type", "UNKNOWN"),
                })
            return results

    def health_check(self) -> bool:
        return self.persistence_file.parent.exists()


class Neo4jGraphStore(BaseGraphStore):
    """Production Neo4j driver using bolt protocol and Cypher queries."""

    def __init__(
        self,
        uri: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
    ):
        from neo4j import GraphDatabase

        self.uri = uri or settings.NEO4J_URI
        self.username = username or settings.NEO4J_USERNAME
        self.password = password or settings.NEO4J_PASSWORD
        self.driver = GraphDatabase.driver(self.uri, auth=(self.username, self.password))
        logger.info(f"Initialized Neo4jGraphStore at {self.uri}")

    def index_document_graph(
        self,
        document_id: str,
        document_name: str,
        chunks: List[Chunk],
        graph: ExtractedGraph,
    ) -> int:
        with self.driver.session() as session:
            # 1. Merge Document node
            session.run(
                """
                MERGE (d:Document {id: $doc_id})
                SET d.name = $doc_name
                """,
                doc_id=document_id,
                doc_name=document_name,
            )

            # 2. Batch merge chunks and sections
            chunk_params = []
            for chunk in chunks:
                chunk_params.append({
                    "chunk_id": chunk.chunk_id,
                    "doc_id": document_id,
                    "page_number": chunk.metadata.page_number,
                    "section": chunk.metadata.section,
                    "text": chunk.text,
                    "source": chunk.metadata.source,
                    "entities": chunk.entities,
                })

            session.run(
                """
                UNWIND $chunks AS c
                MERGE (chk:Chunk {id: c.chunk_id})
                SET chk.text = c.text,
                    chk.page_number = c.page_number,
                    chk.section = c.section,
                    chk.document_id = c.doc_id,
                    chk.source = c.source
                WITH chk, c
                MATCH (d:Document {id: c.doc_id})
                MERGE (d)-[:DOCUMENT_CONTAINS_CHUNK]->(chk)
                WITH chk, c
                MERGE (s:Section {name: c.section, document_id: c.doc_id})
                MERGE (chk)-[:IN_SECTION]->(s)
                """,
                chunks=chunk_params,
            )

            # 3. Merge Entities and Mentions
            entity_params = [
                {
                    "name": e.name,
                    "type": e.type.value if hasattr(e.type, "value") else str(e.type),
                    "description": e.description or "",
                }
                for e in graph.entities
            ]
            if entity_params:
                session.run(
                    """
                    UNWIND $entities AS e
                    MERGE (ent:Entity {name: toLower(e.name)})
                    SET ent.display_name = e.name, ent.type = e.type, ent.description = e.description
                    """,
                    entities=entity_params,
                )

            # 4. Link Chunks to Entities
            for chunk in chunks:
                if chunk.entities:
                    session.run(
                        """
                        MATCH (chk:Chunk {id: $chunk_id})
                        UNWIND $entities AS ent_name
                        MATCH (ent:Entity {name: toLower(ent_name)})
                        MERGE (chk)-[:CHUNK_MENTIONS_ENTITY]->(ent)
                        """,
                        chunk_id=chunk.chunk_id,
                        entities=chunk.entities,
                    )

            # 5. Entity-to-Entity relations
            relation_params = [
                {
                    "source": r.source_entity.strip().lower(),
                    "target": r.target_entity.strip().lower(),
                    "rel_type": r.relation_type,
                    "confidence": r.confidence,
                }
                for r in graph.relations
            ]
            if relation_params:
                session.run(
                    """
                    UNWIND $relations AS r
                    MATCH (s:Entity {name: r.source})
                    MATCH (t:Entity {name: r.target})
                    CALL apoc.create.relationship(s, r.rel_type, {confidence: r.confidence}, t)
                    YIELD rel
                    RETURN count(rel)
                    """,
                    relations=relation_params,
                )

        return len(chunks)

    def find_chunks_by_entities(
        self,
        entity_names: List[str],
        top_k: int = 5,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        clean_names = [n.strip().lower() for n in entity_names]
        query = """
        UNWIND $names AS n
        MATCH (ent:Entity {name: n})<-[:CHUNK_MENTIONS_ENTITY]-(chk:Chunk)
        WHERE ($doc_ids IS NULL OR chk.document_id IN $doc_ids)
        RETURN chk.id AS chunk_id,
               chk.document_id AS document_id,
               chk.page_number AS page_number,
               chk.section AS section,
               chk.text AS text,
               chk.source AS source,
               count(ent) AS score
        ORDER BY score DESC
        LIMIT $top_k
        """
        with self.driver.session() as session:
            result = session.run(query, names=clean_names, doc_ids=document_ids, top_k=top_k)
            retrieved = []
            for record in result:
                retrieved.append(
                    RetrievedChunk(
                        chunk_id=record["chunk_id"],
                        document_id=record["document_id"],
                        document_name="document",
                        page_number=record["page_number"],
                        section=record["section"],
                        text=record["text"],
                        score=float(record["score"]),
                        source_engine="graph",
                        source=record["source"],
                    )
                )
            return retrieved

    def delete_document_graph(self, document_id: str) -> bool:
        with self.driver.session() as session:
            session.run(
                """
                MATCH (d:Document {id: $doc_id})
                OPTIONAL MATCH (d)-[:DOCUMENT_CONTAINS_CHUNK]->(chk:Chunk)
                DETACH DELETE chk, d
                """,
                doc_id=document_id,
            )
        return True

    def get_related_entities(self, entity_name: str, depth: int = 1) -> List[Dict[str, Any]]:
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (s:Entity {name: toLower($name)})-[r]-(t:Entity)
                RETURN type(r) AS relationship, t.display_name AS target_entity, t.type AS target_type
                LIMIT 20
                """,
                name=entity_name,
            )
            return [dict(record) for record in result]

    def health_check(self) -> bool:
        try:
            with self.driver.session() as session:
                result = session.run("RETURN 1 as val")
                return result.single()["val"] == 1
        except Exception as e:
            logger.warning(f"Neo4j health check failed: {e}")
            return False


_graph_store_instance: Optional[BaseGraphStore] = None
_graph_store_lock = threading.Lock()


def get_graph_store() -> BaseGraphStore:
    """Factory creating singleton graph store based on configuration."""
    global _graph_store_instance
    with _graph_store_lock:
        if _graph_store_instance is None:
            if settings.USE_LOCAL_GRAPH_STORE:
                _graph_store_instance = LocalGraphStore()
            else:
                _graph_store_instance = Neo4jGraphStore()
        return _graph_store_instance
