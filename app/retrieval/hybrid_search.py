"""Hybrid Retrieval Engine combining Dense Vector, Lexical BM25, and Knowledge Graph Search.

Pipeline:
Query
↓
Query understanding & Entity resolution
↓
Concurrent / Multi-source retrieval:
  ├── Vector search (Pinecone / Local)
  ├── BM25 search (Okapi)
  └── Graph traversal (Neo4j / Local)
↓
Score normalization & deduplication
↓
Weighted fusion:
  score = (vector_weight * v) + (bm25_weight * bm) + (graph_weight * g)
↓
Contextual Reranking
↓
Top-K Context Chunks
"""

import logging
from typing import Dict, List, Optional

from app.config import settings
from app.models import RetrievedChunk
from app.retrieval.bm25_search import BM25Retriever
from app.retrieval.graph_search import GraphRetriever
from app.retrieval.reranker import BaseReranker, get_reranker
from app.retrieval.vector_search import VectorRetriever

logger = logging.getLogger(__name__)


class HybridRetriever:
    """Orchestrates multi-channel retrieval, score fusion, and reranking."""

    def __init__(
        self,
        vector_retriever: Optional[VectorRetriever] = None,
        bm25_retriever: Optional[BM25Retriever] = None,
        graph_retriever: Optional[GraphRetriever] = None,
        reranker: Optional[BaseReranker] = None,
        vector_weight: Optional[float] = None,
        bm25_weight: Optional[float] = None,
        graph_weight: Optional[float] = None,
    ):
        self.vector_retriever = vector_retriever or VectorRetriever()
        self.bm25_retriever = bm25_retriever or BM25Retriever()
        self.graph_retriever = graph_retriever or GraphRetriever()
        self.reranker = reranker or get_reranker()

        self.vector_weight = vector_weight if vector_weight is not None else settings.VECTOR_WEIGHT
        self.bm25_weight = bm25_weight if bm25_weight is not None else settings.BM25_WEIGHT
        self.graph_weight = graph_weight if graph_weight is not None else settings.GRAPH_WEIGHT

        # Normalize weights to sum to 1.0
        total_w = self.vector_weight + self.bm25_weight + self.graph_weight
        if total_w > 0:
            self.vector_weight /= total_w
            self.bm25_weight /= total_w
            self.graph_weight /= total_w

    def search(
        self,
        query: str,
        top_k: int = 5,
        document_ids: Optional[List[str]] = None,
        custom_weights: Optional[Dict[str, float]] = None,
    ) -> List[RetrievedChunk]:
        """Executes hybrid multi-channel retrieval, deduplicates, and reranks."""
        candidate_pool_size = max(top_k * 3, settings.RETRIEVAL_CANDIDATE_POOL_SIZE)

        # 1. Execute individual retrievers
        v_results = self.vector_retriever.search(query, top_k=candidate_pool_size, document_ids=document_ids)
        bm_results = self.bm25_retriever.search(query, top_k=candidate_pool_size, document_ids=document_ids)
        g_results = self.graph_retriever.search(query, top_k=candidate_pool_size, document_ids=document_ids)

        # Weights
        vw = custom_weights.get("vector_weight", self.vector_weight) if custom_weights else self.vector_weight
        bmw = custom_weights.get("bm25_weight", self.bm25_weight) if custom_weights else self.bm25_weight
        gw = custom_weights.get("graph_weight", self.graph_weight) if custom_weights else self.graph_weight

        # 2. Merge and deduplicate by chunk_id
        merged: Dict[str, RetrievedChunk] = {}
        component_scores: Dict[str, Dict[str, float]] = {}

        for chunk in v_results:
            cid = chunk.chunk_id
            merged[cid] = chunk
            component_scores.setdefault(cid, {})["vector"] = chunk.score

        for chunk in bm_results:
            cid = chunk.chunk_id
            if cid not in merged:
                merged[cid] = chunk
            else:
                # Merge entities
                merged[cid].entities = list(set(merged[cid].entities + chunk.entities))
            component_scores.setdefault(cid, {})["bm25"] = chunk.score

        for chunk in g_results:
            cid = chunk.chunk_id
            if cid not in merged:
                merged[cid] = chunk
            else:
                merged[cid].entities = list(set(merged[cid].entities + chunk.entities))
            component_scores.setdefault(cid, {})["graph"] = chunk.score

        # 3. Calculate weighted composite score
        fused_candidates: List[RetrievedChunk] = []
        for cid, chunk in merged.items():
            scores = component_scores.get(cid, {})
            v_s = scores.get("vector", 0.0)
            b_s = scores.get("bm25", 0.0)
            g_s = scores.get("graph", 0.0)

            fused_score = (vw * v_s) + (bmw * b_s) + (gw * g_s)
            chunk_copy = chunk.model_copy()
            chunk_copy.score = round(fused_score, 4)
            chunk_copy.source_engine = "hybrid"
            fused_candidates.append(chunk_copy)

        # Sort descending by fused score
        fused_candidates.sort(key=lambda x: x.score, reverse=True)

        # 4. Contextual Reranking
        top_candidates = fused_candidates[:candidate_pool_size]
        final_reranked = self.reranker.rerank(query, top_candidates, top_k=top_k)

        logger.info(
            f"Hybrid search: fused {len(merged)} unique chunks (V:{len(v_results)}, BM:{len(bm_results)}, G:{len(g_results)}) -> top {len(final_reranked)}"
        )
        return final_reranked


def get_hybrid_retriever() -> HybridRetriever:
    return HybridRetriever()
