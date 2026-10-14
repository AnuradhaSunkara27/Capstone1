"""End-to-End Ingestion Pipeline Orchestrator.

Executes:
Document Download
→ Docling parsing/layout detection
→ Semantic chunking
→ PII detection/redaction
→ Entity extraction
→ Metadata enrichment
→ Embedding generation
→ Vector indexing (Pinecone)
→ Graph construction (Neo4j)
→ State machine updates (DynamoDB)
"""

import logging
import time
from typing import Optional

from app.ingestion.chunker import SemanticChunker
from app.ingestion.entity_extractor import EntityExtractor, get_entity_extractor
from app.ingestion.parser import DoclingParser
from app.ingestion.pii_redactor import PIIRedactor, get_pii_redactor
from app.models import DocumentState, DocumentStatus
from app.retrieval.embeddings import BaseEmbeddings, get_embedding_provider
from app.storage.dynamodb import BaseStateStore, get_state_store
from app.storage.neo4j import BaseGraphStore, get_graph_store
from app.storage.pinecone import BaseVectorStore, get_vector_store
from app.storage.s3 import BaseStorageClient, get_storage_client

logger = logging.getLogger(__name__)


class IngestionPipeline:
    """Orchestrates document ingestion with state machine transitions and error handling."""

    def __init__(
        self,
        storage_client: Optional[BaseStorageClient] = None,
        state_store: Optional[BaseStateStore] = None,
        parser: Optional[DoclingParser] = None,
        chunker: Optional[SemanticChunker] = None,
        pii_redactor: Optional[PIIRedactor] = None,
        entity_extractor: Optional[EntityExtractor] = None,
        embedding_provider: Optional[BaseEmbeddings] = None,
        vector_store: Optional[BaseVectorStore] = None,
        graph_store: Optional[BaseGraphStore] = None,
    ):
        self.storage = storage_client or get_storage_client()
        self.state_store = state_store or get_state_store()
        self.parser = parser or DoclingParser()
        self.chunker = chunker or SemanticChunker()
        self.pii_redactor = pii_redactor or get_pii_redactor()
        self.entity_extractor = entity_extractor or get_entity_extractor()
        self.embeddings = embedding_provider or get_embedding_provider()
        self.vector_store = vector_store or get_vector_store()
        self.graph_store = graph_store or get_graph_store()

    def process_document(self, document_id: str) -> DocumentState:
        """Processes a queued document through all ingestion stages idempotently."""
        doc_state = self.state_store.get_document(document_id)
        if not doc_state:
            raise ValueError(f"Document {document_id} not registered in state store.")

        # Idempotency check: if already processed, do not duplicate indexing
        if doc_state.status == DocumentStatus.DONE:
            logger.info(f"Document {document_id} already marked DONE. Skipping reprocessing.")
            return doc_state

        logger.info(f"Starting ingestion for document {document_id} ({doc_state.filename})")
        start_time = time.perf_counter()

        # Transition status to PROCESSING
        try:
            self.state_store.update_status(
                document_id=document_id,
                from_status=None,  # Allow transition from QUEUED or RETRYING
                to_status=DocumentStatus.PROCESSING,
            )
        except Exception as e:
            logger.error(f"Failed to set status PROCESSING for {document_id}: {e}")
            raise

        try:
            # 1. Download file bytes
            file_bytes = self.storage.download_file(doc_state.s3_key)

            # 2. Parse layout, headings, paragraphs, and tables
            parsed_doc = self.parser.parse_bytes(file_bytes, document_id, doc_state.filename)

            # 3. Semantic chunking
            chunks = self.chunker.chunk_document(parsed_doc)
            if not chunks:
                raise ValueError(f"Document {document_id} produced 0 chunks after parsing.")

            # 4. PII Redaction & Entity Extraction per chunk
            for chunk in chunks:
                self.pii_redactor.redact_chunk(chunk)
                # Populates chunk.entities
                self.entity_extractor.extract_from_chunk(chunk)

            # 5. Embedding Generation
            chunk_texts = [c.text for c in chunks]
            embeddings = self.embeddings.embed_documents(chunk_texts)
            for chunk, emb in zip(chunks, embeddings):
                chunk.embedding = emb

            # 6. Pinecone Vector Indexing
            # Clean existing chunks first to maintain idempotency
            self.vector_store.delete_by_document(document_id)
            indexed_vectors = self.vector_store.upsert_chunks(chunks)

            # 7. Neo4j Graph Indexing
            # Clean existing document graph
            self.graph_store.delete_document_graph(document_id)
            extracted_graph = self.entity_extractor.extract_from_chunks(chunks)
            self.graph_store.index_document_graph(
                document_id=document_id,
                document_name=doc_state.filename,
                chunks=chunks,
                graph=extracted_graph,
            )

            # 8. Record Completion
            duration = round(time.perf_counter() - start_time, 3)
            updated_state = self.state_store.update_status(
                document_id=document_id,
                from_status=DocumentStatus.PROCESSING,
                to_status=DocumentStatus.DONE,
                chunk_count=len(chunks),
                entity_count=len(extracted_graph.entities),
                duration_seconds=duration,
                metadata={
                    "total_pages": parsed_doc.total_pages,
                    "indexed_vectors": indexed_vectors,
                    "indexed_relations": len(extracted_graph.relations),
                },
            )
            logger.info(
                f"Ingestion succeeded for {document_id} in {duration}s: {len(chunks)} chunks, {len(extracted_graph.entities)} entities"
            )
            return updated_state

        except Exception as e:
            duration = round(time.perf_counter() - start_time, 3)
            logger.exception(f"Ingestion failed for document {document_id}: {e}")
            try:
                self.state_store.update_status(
                    document_id=document_id,
                    from_status=None,
                    to_status=DocumentStatus.FAILED,
                    error_message=str(e),
                    duration_seconds=duration,
                )
            except Exception as store_err:
                logger.error(f"Failed to update FAILED status in state store: {store_err}")
            raise


def get_ingestion_pipeline() -> IngestionPipeline:
    return IngestionPipeline()
