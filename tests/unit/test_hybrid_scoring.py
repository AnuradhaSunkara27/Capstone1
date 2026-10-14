"""Unit tests for hybrid search fusion weights, deduplication, and score normalization."""

from app.models import RetrievedChunk
from app.retrieval.hybrid_search import HybridRetriever


class MockSubRetriever:
    def __init__(self, results):
        self.results = results

    def search(self, query, top_k=10, document_ids=None):
        return self.results


def test_hybrid_search_fusion_and_deduplication():
    # Common chunk returned by both Vector and BM25
    chunk_shared = RetrievedChunk(
        chunk_id="shared_1",
        document_id="doc1",
        document_name="doc.pdf",
        page_number=1,
        section="Overview",
        text="Shared chunk text",
        score=1.0,
        source_engine="vector",
        source="doc.pdf",
    )
    chunk_v_only = RetrievedChunk(
        chunk_id="v_only",
        document_id="doc1",
        document_name="doc.pdf",
        page_number=2,
        section="Details",
        text="Vector only chunk text",
        score=0.8,
        source_engine="vector",
        source="doc.pdf",
    )

    vector_mock = MockSubRetriever([chunk_shared, chunk_v_only])
    bm25_mock = MockSubRetriever([chunk_shared])
    graph_mock = MockSubRetriever([])

    retriever = HybridRetriever(
        vector_retriever=vector_mock,  # type: ignore
        bm25_retriever=bm25_mock,  # type: ignore
        graph_retriever=graph_mock,  # type: ignore
        vector_weight=0.6,
        bm25_weight=0.4,
        graph_weight=0.0,
    )

    results = retriever.search("query", top_k=5)

    # Verify deduplication
    chunk_ids = [c.chunk_id for c in results]
    assert len(chunk_ids) == len(set(chunk_ids))
    assert "shared_1" in chunk_ids

    # Top result should be the shared chunk as it received scores from both vector and bm25
    assert results[0].chunk_id == "shared_1"
