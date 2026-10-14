"""Main FastAPI Application Entrypoint.

Distributed Document Ingestion + RAG Pipeline.
"""

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.middleware import CorrelationIdMiddleware
from app.api.routes import documents, health, query
from app.config import settings

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event handler for startup checks and clean shutdown."""
    logger.info(f"Starting {settings.APP_NAME} in '{settings.ENVIRONMENT}' mode...")
    logger.info(
        f"Configuration: USE_MOCK_LLM={settings.USE_MOCK_LLM}, "
        f"USE_LOCAL_STORAGE={settings.USE_LOCAL_STORAGE}, "
        f"USE_LOCAL_VECTOR_STORE={settings.USE_LOCAL_VECTOR_STORE}, "
        f"USE_LOCAL_GRAPH_STORE={settings.USE_LOCAL_GRAPH_STORE}"
    )
    yield
    logger.info(f"Shutting down {settings.APP_NAME}...")


def create_app() -> FastAPI:
    """Application factory for FastAPI service."""
    app = FastAPI(
        title="Distributed Document Ingestion + RAG Pipeline",
        description=(
            "Production-grade distributed RAG platform supporting asynchronous PDF layout parsing (Docling), "
            "semantic chunking, PII redaction, entity extraction, Pinecone vector indexing, "
            "Neo4j knowledge graph construction, hybrid retrieval (Vector + BM25 + Graph), "
            "contextual reranking, and citation-backed generation via Amazon Bedrock."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Middleware
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register Routers
    # Direct root routes (as specified in specification 18)
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(query.router)

    # Also versioned prefix /api/v1
    app.include_router(health.router, prefix=settings.API_V1_STR)
    app.include_router(documents.router, prefix=settings.API_V1_STR)
    app.include_router(query.router, prefix=settings.API_V1_STR)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=settings.DEBUG)
