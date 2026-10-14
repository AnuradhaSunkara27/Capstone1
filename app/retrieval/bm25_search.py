"""Lexical keyword retrieval using Okapi BM25."""

import logging
import re
from typing import List, Optional
from rank_bm25 import BM25Okapi

from app.models import Chunk, RetrievedChunk
from app.storage.pinecone import BaseVectorStore, get_vector_store

logger = logging.getLogger(__name__)


def tokenize(text: str) -> List[str]:
    """Tokenizes text into lowercase alphanumeric words."""
    return [w.lower() for w in re.findall(r"\b\w+\b", text) if len(w) > 1]


class BM25Retriever:
    """Okapi BM25 retriever for exact keyword matching, acronyms, and product IDs."""

    def __init__(self, vector_store: Optional[BaseVectorStore] = None):
        self.vector_store = vector_store or get_vector_store()

    def search(
        self,
        query: str,
        top_k: int = 10,
        document_ids: Optional[List[str]] = None,
    ) -> List[RetrievedChunk]:
        """Runs BM25 lexical search over stored chunks and returns normalized results."""
        # 1. Fetch available chunk corpus
        all_chunks: List[Chunk] = self.vector_store.get_all_chunks()
        if document_ids:
            all_chunks = [c for c in all_chunks if c.metadata.document_id in document_ids]

        if not all_chunks:
            logger.debug("BM25: Corpus is empty or filtered out completely.")
            return []

        # 2. Tokenize corpus & query
        tokenized_corpus = [tokenize(c.text) for c in all_chunks]
        tokenized_query = tokenize(query)

        if not tokenized_query:
            return []

        bm25 = BM25Okapi(tokenized_corpus)
        raw_scores = bm25.get_scores(tokenized_query)

        max_score = max(raw_scores) if len(raw_scores) > 0 else 0.0
        if max_score <= 0.0:
            return []

        # 3. Rank and normalize scores
        scored_pairs = list(zip(raw_scores, all_chunks))
        scored_pairs.sort(key=lambda x: x[0], reverse=True)

        results: List[RetrievedChunk] = []
        for score, chunk in scored_pairs[:top_k]:
            if score <= 0.0:
                continue
            normalized_score = min(1.0, score / max_score)
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.metadata.document_id,
                    document_name=chunk.metadata.document_name,
                    page_number=chunk.metadata.page_number,
                    section=chunk.metadata.section,
                    text=chunk.text,
                    score=float(normalized_score),
                    source_engine="bm25",
                    entities=chunk.entities,
                    source=chunk.metadata.source,
                )
            )

        logger.debug(f"BM25 search returned {len(results)} chunks for query: '{query[:40]}...'")
        return results
