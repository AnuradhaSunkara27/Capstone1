"""Information Retrieval evaluation metrics: Precision@k, Recall@k, MRR."""

from typing import List
from app.models import ExpectedSource, RetrievedChunk


def _is_match(retrieved: RetrievedChunk, expected: ExpectedSource) -> bool:
    """Checks if a retrieved chunk matches an expected source document and optional page."""
    retrieved_doc = retrieved.document_name.lower().replace(".pdf", "").strip()
    expected_doc = expected.document_name.lower().replace(".pdf", "").strip()

    if expected_doc not in retrieved_doc and retrieved_doc not in expected_doc:
        return False

    if expected.page_number is not None and retrieved.page_number != expected.page_number:
        return False

    return True


def precision_at_k(retrieved: List[RetrievedChunk], expected_sources: List[ExpectedSource], k: int = 5) -> float:
    """Computes Precision@k: fraction of top-k retrieved chunks that are relevant."""
    if not retrieved or not expected_sources or k <= 0:
        return 0.0

    top_k_chunks = retrieved[:k]
    relevant_count = 0

    for chunk in top_k_chunks:
        for exp in expected_sources:
            if _is_match(chunk, exp):
                relevant_count += 1
                break

    return round(relevant_count / min(k, len(top_k_chunks)), 4)


def recall_at_k(retrieved: List[RetrievedChunk], expected_sources: List[ExpectedSource], k: int = 5) -> float:
    """Computes Recall@k: fraction of expected sources present in the top-k retrieved chunks."""
    if not expected_sources or not retrieved or k <= 0:
        return 0.0

    top_k_chunks = retrieved[:k]
    covered_sources = 0

    for exp in expected_sources:
        for chunk in top_k_chunks:
            if _is_match(chunk, exp):
                covered_sources += 1
                break

    return round(covered_sources / len(expected_sources), 4)


def mean_reciprocal_rank(retrieved: List[RetrievedChunk], expected_sources: List[ExpectedSource]) -> float:
    """Computes Reciprocal Rank of the first relevant retrieved document."""
    if not retrieved or not expected_sources:
        return 0.0

    for rank, chunk in enumerate(retrieved, start=1):
        for exp in expected_sources:
            if _is_match(chunk, exp):
                return round(1.0 / rank, 4)

    return 0.0
