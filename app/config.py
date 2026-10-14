"""Application Configuration.

Centralized Pydantic BaseSettings management with environment variable loading,
production AWS defaults, and clear local development fallbacks.
"""

from pathlib import Path
from typing import List, Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environment
    ENVIRONMENT: str = Field(default="development", description="development | staging | production")
    APP_NAME: str = "Distributed Document Ingestion + RAG Pipeline"
    API_V1_STR: str = "/api/v1"
    PORT: int = 8000
    HOST: str = "0.0.0.0"
    DEBUG: bool = False

    # AWS Configuration
    AWS_REGION: str = Field(default="us-east-1", description="AWS Region")
    AWS_ACCESS_KEY_ID: Optional[str] = Field(default=None, description="AWS Access Key")
    AWS_SECRET_ACCESS_KEY: Optional[str] = Field(default=None, description="AWS Secret Key")
    AWS_ENDPOINT_URL: Optional[str] = Field(default=None, description="Custom endpoint for LocalStack if used")

    # AWS Bedrock
    BEDROCK_MODEL_ID: str = Field(
        default="anthropic.claude-3-5-sonnet-20241022-v2:0",
        description="Bedrock Foundation Model ID",
    )
    BEDROCK_EMBEDDING_MODEL: str = Field(
        default="amazon.titan-embed-text-v2:0",
        description="Bedrock Embedding Model ID",
    )
    EMBEDDING_DIMENSION: int = 1536

    # AWS S3 Storage
    S3_BUCKET: str = Field(default="rag-platform-documents-bucket", description="S3 Bucket for uploaded raw documents")

    # AWS DynamoDB
    DYNAMODB_TABLE: str = Field(default="rag_document_state", description="DynamoDB Table for document state machine")

    # AWS SQS
    SQS_QUEUE_URL: str = Field(
        default="https://sqs.us-east-1.amazonaws.com/123456789012/rag-ingestion-queue",
        description="SQS primary queue URL",
    )
    SQS_DLQ_URL: str = Field(
        default="https://sqs.us-east-1.amazonaws.com/123456789012/rag-ingestion-dlq",
        description="SQS Dead-Letter Queue URL",
    )

    # Pinecone Vector Database
    PINECONE_API_KEY: Optional[str] = Field(default=None, description="Pinecone API Key")
    PINECONE_INDEX: str = Field(default="rag-documents-index", description="Pinecone Index Name")
    PINECONE_NAMESPACE: str = Field(default="default", description="Pinecone Namespace")

    # Neo4j Graph Database
    NEO4J_URI: str = Field(default="bolt://localhost:7687", description="Neo4j Connection URI")
    NEO4J_USERNAME: str = Field(default="neo4j", description="Neo4j Username")
    NEO4J_PASSWORD: str = Field(default="rag_password_123", description="Neo4j Password")

    # Observability & LangSmith
    LANGSMITH_API_KEY: Optional[str] = Field(default=None, description="LangSmith API Key")
    LANGSMITH_PROJECT: str = Field(default="rag-platform-prod", description="LangSmith Project Name")
    LANGSMITH_TRACING: bool = Field(default=False, description="Enable LangSmith Tracing")
    LANGCHAIN_ENDPOINT: str = Field(default="https://api.smith.langchain.com", description="LangSmith Endpoint")

    # Local Development & Mock Flags (explicitly decoupled fallbacks)
    USE_MOCK_LLM: bool = Field(default=True, description="Use local deterministic LLM when AWS credentials are absent")
    USE_MOCK_EMBEDDINGS: bool = Field(default=True, description="Use local embedding provider")
    USE_LOCAL_STORAGE: bool = Field(default=True, description="Use local disk storage instead of AWS S3")
    USE_LOCAL_STATE_STORE: bool = Field(default=True, description="Use local state store instead of AWS DynamoDB")
    USE_LOCAL_VECTOR_STORE: bool = Field(default=True, description="Use local in-memory vector store instead of Pinecone")
    USE_LOCAL_GRAPH_STORE: bool = Field(default=True, description="Use local graph store instead of remote Neo4j")
    USE_LOCAL_QUEUE: bool = Field(default=True, description="Use local in-memory/file queue instead of AWS SQS")

    # Local Storage Paths
    LOCAL_STORAGE_DIR: str = "./local_storage/s3"
    LOCAL_STATE_FILE: str = "./local_storage/dynamodb_state.json"
    LOCAL_VECTOR_FILE: str = "./local_storage/vector_store.json"
    LOCAL_GRAPH_FILE: str = "./local_storage/graph_store.json"

    # Ingestion & Chunking
    CHUNK_SIZE: int = Field(default=500, description="Target chunk size in characters")
    CHUNK_OVERLAP: int = Field(default=100, description="Chunk overlap in characters")
    MAX_UPLOAD_SIZE_MB: int = Field(default=25, description="Maximum PDF upload size in MB")
    ALLOWED_EXTENSIONS: List[str] = Field(default_factory=lambda: [".pdf"])

    # Hybrid Retrieval Weights
    VECTOR_WEIGHT: float = Field(default=0.5, description="Weight for vector similarity (0.0 to 1.0)")
    BM25_WEIGHT: float = Field(default=0.3, description="Weight for BM25 lexical score (0.0 to 1.0)")
    GRAPH_WEIGHT: float = Field(default=0.2, description="Weight for graph relation score (0.0 to 1.0)")
    RETRIEVAL_CANDIDATE_POOL_SIZE: int = Field(default=15, description="Initial pool size per retriever before fusion")
    RERANK_TOP_K: int = Field(default=5, description="Final number of chunks returned after reranking")

    # Worker Configuration
    WORKER_POLL_INTERVAL_SECONDS: float = Field(default=1.0, description="Polling interval in seconds")
    WORKER_MAX_RETRIES: int = Field(default=3, description="Max retry count before moving to DLQ")
    WORKER_VISIBILITY_TIMEOUT: int = Field(default=60, description="Visibility timeout in seconds")


settings = Settings()
