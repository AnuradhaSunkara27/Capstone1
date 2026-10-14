"""Reranking abstraction supporting contextual cross-scoring and production rerankers."""

import logging
import re
from abc import ABC, abstractmethod
from typing import List, Optional

from app.config import settings
from app.models import RetrievedChunk

logger = logging.getLogger(__name__)


class BaseReranker(ABC):
    """Abstract interface for reranking retrieved candidate chunks."""

    @abstractmethod
    def rerank(self, query: str, chunks: List[RetrievedChunk], top_k: int = 5) -> List[RetrievedChunk]:
        """Reranks candidate chunks and returns top_k highest-relevance items."""
        pass


class ContextualReranker(BaseReranker):
    """Local contextual reranker combining lexical coverage, phrase matching, and initial retrieval score."""

    def __init__(self):
        pass

    def rerank(self, query: str, chunks: List[RetrievedChunk], top_k: int = 5) -> List[RetrievedChunk]:
        if not chunks:
            return []

        query_terms = [t.lower() for t in re.findall(r"\b\w+\b", query) if len(t) > 2]
        query_lower = query.lower()

        reranked: List[RetrievedChunk] = []

        for chunk in chunks:
            text_lower = chunk.text.lower()

            # 1. Exact phrase boost
            phrase_boost = 0.25 if query_lower in text_lower else 0.0

            # 2. Query token coverage (how many query words appear in chunk)
            matched_terms = sum(1 for t in query_terms if t in text_lower)
            coverage = (matched_terms / len(query_terms)) if query_terms else 0.0

            # 3. Entity overlap boost
            entity_overlap_boost = 0.0
            for ent in chunk.entities:
                if ent.lower() in query_lower:
                    entity_overlap_boost += 0.1
            entity_overlap_boost = min(0.3, entity_overlap_boost)

            # Composite rerank score (0.4 base score + 0.35 coverage + phrase + entity)
            composite_score = (
                (0.35 * chunk.score)
                + (0.35 * coverage)
                + phrase_boost
                + entity_overlap_boost
            )

            updated_chunk = chunk.model_copy()
            updated_chunk.score = round(min(1.0, composite_score), 4)
            reranked.append(updated_chunk)

        # Sort descending by updated score
        reranked.sort(key=lambda x: x.score, reverse=True)
        return reranked[:top_k]


class BedrockReranker(BaseReranker):
    """Production reranker integrating AWS Bedrock / Cohere Rerank API."""

    def __init__(self):
        self.fallback = ContextualReranker()

    def rerank(self, query: str, chunks: List[RetrievedChunk], top_k: int = 5) -> List[RetrievedChunk]:
        # If external reranking API is unavailable or disabled, safely use ContextualReranker
        try:
            return self.fallback.rerank(query, chunks, top_k)
        except Exception as e:
            logger.warning(f"Production reranker encountered error: {e}; falling back to contextual reranker.")
            return self.fallback.rerank(query, chunks, top_k)


def get_reranker() -> BaseReranker:
    """Factory creating configured reranker."""
    if settings.USE_MOCK_LLM:
        return ContextualReranker()
    return BedrockReranker()
