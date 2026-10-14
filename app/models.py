"""Data models and schemas for the Distributed Document Ingestion + RAG Pipeline.

All schemas are strictly typed with Pydantic v2.
"""

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------
# Document State Machine & Life Cycle
# ---------------------------------------------------------

class DocumentStatus(str, Enum):
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    DONE = "DONE"
    FAILED = "FAILED"
    RETRYING = "RETRYING"
    DELETING = "DELETING"


class DocumentMetadata(BaseModel):
    document_id: str = Field(..., description="Unique UUID for the document")
    filename: str = Field(..., description="Original filename uploaded by client")
    s3_key: str = Field(..., description="S3 or local storage key/path")
    content_type: str = Field(default="application/pdf", description="MIME type")
    file_size_bytes: int = Field(default=0, description="Size in bytes")
    upload_timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="ISO 8601 upload timestamp",
    )
    extra: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary custom metadata")


class DocumentState(BaseModel):
    document_id: str
    filename: str
    s3_key: str
    status: DocumentStatus = DocumentStatus.QUEUED
    upload_timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completion_timestamp: Optional[str] = None
    retry_count: int = 0
    error_message: Optional[str] = None
    chunk_count: int = 0
    entity_count: int = 0
    processing_duration_seconds: Optional[float] = None
    file_size_bytes: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------
# Chunks & Structure
# ---------------------------------------------------------

class ChunkMetadata(BaseModel):
    document_id: str
    document_name: str
    page_number: int = Field(default=1, description="1-indexed source page")
    section: str = Field(default="General", description="Section header or chapter title")
    chunk_id: str = Field(..., description="Deterministic chunk identifier")
    source: str = Field(..., description="Full path or URI")
    char_start: int = 0
    char_end: int = 0
    is_pii_redacted: bool = False
    redacted_types: List[str] = Field(default_factory=list)


class Chunk(BaseModel):
    chunk_id: str
    text: str = Field(..., description="Sanitized/PII-redacted text")
    raw_text: Optional[str] = Field(default=None, description="Pre-redacted text (internal only)")
    metadata: Optional[ChunkMetadata] = None
    embedding: Optional[List[float]] = None
    entities: List[str] = Field(default_factory=list)


# ---------------------------------------------------------
# Entities & Graph Relations
# ---------------------------------------------------------

class EntityType(str, Enum):
    PERSON = "PERSON"
    ORGANIZATION = "ORGANIZATION"
    PRODUCT = "PRODUCT"
    DRUG = "DRUG"
    DISEASE = "DISEASE"
    TECHNOLOGY = "TECHNOLOGY"
    LEGAL_ENTITY = "LEGAL_ENTITY"
    LOCATION = "LOCATION"
    DATE = "DATE"
    REGULATION = "REGULATION"
    OTHER = "OTHER"


class Entity(BaseModel):
    name: str
    type: EntityType = EntityType.OTHER
    description: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class Relation(BaseModel):
    source_entity: str
    relation_type: str = Field(..., description="e.g., MENTIONS, MANUFACTURES, WORKS_FOR, GOVERNS")
    target_entity: str
    chunk_id: Optional[str] = None
    document_id: Optional[str] = None
    confidence: float = 1.0


class ExtractedGraph(BaseModel):
    entities: List[Entity] = Field(default_factory=list)
    relations: List[Relation] = Field(default_factory=list)


# ---------------------------------------------------------
# Retrieval Models
# ---------------------------------------------------------

class RetrievedChunk(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    page_number: int
    section: str
    text: str
    score: float = Field(..., description="Normalized composite retrieval score (0.0 - 1.0)")
    source_engine: str = Field(..., description="Source engine: vector | bm25 | graph | hybrid")
    entities: List[str] = Field(default_factory=list)
    source: str


# ---------------------------------------------------------
# Query & Generation API Models
# ---------------------------------------------------------

class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, description="User's query question")
    top_k: int = Field(default=5, ge=1, le=50, description="Number of top chunks to return")
    document_ids: Optional[List[str]] = Field(default=None, description="Optional scope filter to specific documents")
    vector_weight: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    bm25_weight: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    graph_weight: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class Citation(BaseModel):
    citation_id: int = Field(..., description="Citation index (1, 2, ...)")
    document_name: str
    page_number: int
    section: str
    chunk_id: str
    quoted_claim: str = Field(..., description="Extracted sentence or claim verified against context")


class QueryResponse(BaseModel):
    answer: str = Field(..., description="Context-grounded answer generated by LLM")
    citations: List[Citation] = Field(default_factory=list)
    retrieved_chunks: List[RetrievedChunk] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------
# Document Ingestion API Responses
# ---------------------------------------------------------

class DocumentUploadResponse(BaseModel):
    document_id: str
    filename: str
    status: DocumentStatus
    upload_timestamp: str
    message: str


class DocumentRetryResponse(BaseModel):
    document_id: str
    status: DocumentStatus
    message: str


class DocumentDeleteResponse(BaseModel):
    document_id: str
    deleted: bool
    message: str


# ---------------------------------------------------------
# Evaluation Models
# ---------------------------------------------------------

class ExpectedSource(BaseModel):
    document_name: str
    page_number: Optional[int] = None
    section: Optional[str] = None


class GoldenTestCase(BaseModel):
    id: str
    domain: str  # legal, pharma, tech
    question: str
    expected_answer: str
    expected_sources: List[ExpectedSource]
    expected_entities: Optional[List[str]] = None


class EvaluationResult(BaseModel):
    test_case_id: str
    domain: str
    question: str
    precision_at_k: float
    recall_at_k: float
    mrr: float
    context_relevance: float
    groundedness: float
    answer_relevance: float
    latency_seconds: float


class EvaluationSummary(BaseModel):
    total_cases: int
    mean_precision_at_k: float
    mean_recall_at_k: float
    mean_mrr: float
    mean_context_relevance: float
    mean_groundedness: float
    mean_answer_relevance: float
    avg_latency_seconds: float
    results: List[EvaluationResult] = Field(default_factory=list)


# ---------------------------------------------------------
# Health & Observability Schemas
# ---------------------------------------------------------

class HealthCheckResponse(BaseModel):
    status: str = "healthy"
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    version: str = "1.0.0"


class ReadyCheckResponse(BaseModel):
    status: str = "ready"
    storage_status: str
    state_store_status: str
    vector_store_status: str
    graph_store_status: str
    all_ready: bool


class MetricResponse(BaseModel):
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    total_documents: int
    queued_documents: int
    processing_documents: int
    completed_documents: int
    failed_documents: int
    total_indexed_chunks: int
    total_graph_nodes: int
