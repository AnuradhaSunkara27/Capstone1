"""Dependency injection providers for FastAPI routes."""

from functools import lru_cache
from typing import Annotated
from fastapi import Depends

from app.generation.citations import CitationEngine
from app.generation.llm import BaseLLM, get_llm
from app.generation.prompt_builder import PromptBuilder
from app.ingestion.loader import DocumentLoader
from app.ingestion.pipeline import IngestionPipeline, get_ingestion_pipeline
from app.observability.langsmith import LangSmithTracer, get_tracer
from app.retrieval.hybrid_search import HybridRetriever, get_hybrid_retriever
from app.storage.dynamodb import BaseStateStore, get_state_store
from app.storage.neo4j import BaseGraphStore, get_graph_store
from app.storage.pinecone import BaseVectorStore, get_vector_store
from app.storage.s3 import BaseStorageClient, get_storage_client
from app.workers.tasks import BaseQueue, get_queue


@lru_cache()
def provide_storage() -> BaseStorageClient:
    return get_storage_client()


@lru_cache()
def provide_state_store() -> BaseStateStore:
    return get_state_store()


@lru_cache()
def provide_vector_store() -> BaseVectorStore:
    return get_vector_store()


@lru_cache()
def provide_graph_store() -> BaseGraphStore:
    return get_graph_store()


@lru_cache()
def provide_queue() -> BaseQueue:
    return get_queue()


@lru_cache()
def provide_pipeline() -> IngestionPipeline:
    return get_ingestion_pipeline()


@lru_cache()
def provide_retriever() -> HybridRetriever:
    return get_hybrid_retriever()


@lru_cache()
def provide_llm() -> BaseLLM:
    return get_llm()


@lru_cache()
def provide_prompt_builder() -> PromptBuilder:
    return PromptBuilder()


@lru_cache()
def provide_citation_engine() -> CitationEngine:
    return CitationEngine()


@lru_cache()
def provide_tracer() -> LangSmithTracer:
    return get_tracer()


@lru_cache()
def provide_loader() -> DocumentLoader:
    return DocumentLoader()


# Type aliases for clean endpoint signatures
StorageDep = Annotated[BaseStorageClient, Depends(provide_storage)]
StateStoreDep = Annotated[BaseStateStore, Depends(provide_state_store)]
VectorStoreDep = Annotated[BaseVectorStore, Depends(provide_vector_store)]
GraphStoreDep = Annotated[BaseGraphStore, Depends(provide_graph_store)]
QueueDep = Annotated[BaseQueue, Depends(provide_queue)]
PipelineDep = Annotated[IngestionPipeline, Depends(provide_pipeline)]
RetrieverDep = Annotated[HybridRetriever, Depends(provide_retriever)]
LLMDep = Annotated[BaseLLM, Depends(provide_llm)]
PromptBuilderDep = Annotated[PromptBuilder, Depends(provide_prompt_builder)]
CitationDep = Annotated[CitationEngine, Depends(provide_citation_engine)]
TracerDep = Annotated[LangSmithTracer, Depends(provide_tracer)]
LoaderDep = Annotated[DocumentLoader, Depends(provide_loader)]
