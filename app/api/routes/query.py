"""Query & RAG Generation API routes."""

import logging
import time
from fastapi import APIRouter, HTTPException, status

from app.api.dependencies import (
    CitationDep,
    LLMDep,
    PromptBuilderDep,
    RetrieverDep,
    TracerDep,
)
from app.models import QueryRequest, QueryResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Retrieval & Question Answering"])


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Ask Question Over Ingested Documents",
)
def query_documents(
    request: QueryRequest,
    retriever: RetrieverDep,
    prompt_builder: PromptBuilderDep,
    llm: LLMDep,
    citation_engine: CitationDep,
    tracer: TracerDep,
):
    """Executes hybrid retrieval (Vector + BM25 + Graph), reranking, and citation-grounded LLM generation."""
    start_time = time.perf_counter()

    custom_weights = None
    if any(w is not None for w in [request.vector_weight, request.bm25_weight, request.graph_weight]):
        custom_weights = {}
        if request.vector_weight is not None:
            custom_weights["vector_weight"] = request.vector_weight
        if request.bm25_weight is not None:
            custom_weights["bm25_weight"] = request.bm25_weight
        if request.graph_weight is not None:
            custom_weights["graph_weight"] = request.graph_weight

    # 1. Traced Hybrid Retrieval & Reranking
    with tracer.trace_span("hybrid_retrieval", run_type="retriever", inputs={"question": request.question}) as span:
        retrieved_chunks = retriever.search(
            query=request.question,
            top_k=request.top_k,
            document_ids=request.document_ids,
            custom_weights=custom_weights,
        )
        span["outputs"] = {"retrieved_count": len(retrieved_chunks)}

    # 2. Prompt Construction
    user_prompt = prompt_builder.build_user_prompt(
        question=request.question,
        retrieved_chunks=retrieved_chunks,
    )

    # 3. Traced LLM Generation
    with tracer.trace_span("llm_generation", run_type="llm", inputs={"prompt_len": len(user_prompt)}) as span:
        try:
            raw_answer = llm.generate(
                prompt=user_prompt,
                system_prompt=prompt_builder.system_prompt,
            )
            span["outputs"] = {"answer_len": len(raw_answer)}
        except Exception as e:
            logger.error(f"LLM generation failed: {e}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"LLM generation failed: {str(e)}",
            )

    # 4. Citation Extraction and Claim Verification
    citations, verified_answer = citation_engine.extract_citations(
        answer=raw_answer,
        retrieved_chunks=retrieved_chunks,
    )

    total_duration = round(time.perf_counter() - start_time, 4)

    return QueryResponse(
        answer=verified_answer,
        citations=citations,
        retrieved_chunks=retrieved_chunks,
        metadata={
            "retrieval_count": len(retrieved_chunks),
            "citations_count": len(citations),
            "latency_seconds": total_duration,
            "weights_used": {
                "vector": retriever.vector_weight,
                "bm25": retriever.bm25_weight,
                "graph": retriever.graph_weight,
            },
        },
    )
