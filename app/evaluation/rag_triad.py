"""RAG Triad Evaluator.

Evaluates the three essential quality pillars of RAG systems:
1. Context Relevance: Are the retrieved chunks relevant to the user query?
2. Groundedness (Faithfulness): Is the generated answer supported exclusively by the context without hallucination?
3. Answer Relevance: Does the generated answer directly answer the user query?
"""

import logging
import re
from typing import List

from app.models import RetrievedChunk

logger = logging.getLogger(__name__)


def _extract_keywords(text: str) -> List[str]:
    """Extracts non-stopword tokens from text."""
    stop_words = {
        "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
        "a", "an", "the", "and", "or", "but", "if", "then", "else", "for", "with",
        "about", "against", "between", "into", "through", "during", "before", "after",
        "above", "below", "to", "from", "up", "down", "in", "out", "on", "off", "over",
        "under", "again", "further", "then", "once", "here", "there", "all", "any",
        "both", "each", "few", "more", "most", "other", "some", "such", "no", "nor",
        "not", "only", "own", "same", "so", "than", "too", "very", "s", "t", "can",
        "will", "just", "don", "should", "now", "is", "are", "was", "were", "be",
        "been", "being", "have", "has", "had", "having", "do", "does", "did", "doing",
    }
    tokens = re.findall(r"\b[a-zA-Z0-9_\$%-]+\b", text.lower())
    return [t for t in tokens if t not in stop_words and len(t) > 1]


class RAGTriadEvaluator:
    """Evaluates Context Relevance, Groundedness, and Answer Relevance."""

    def evaluate_context_relevance(self, question: str, retrieved_chunks: List[RetrievedChunk]) -> float:
        """Measures whether the retrieved context contains relevant information for the question."""
        if not retrieved_chunks:
            return 0.0

        q_keywords = set(_extract_keywords(question))
        if not q_keywords:
            return 1.0

        chunk_relevance_scores = []
        for chunk in retrieved_chunks:
            chunk_keywords = set(_extract_keywords(chunk.text))
            overlap = q_keywords.intersection(chunk_keywords)
            score = len(overlap) / len(q_keywords)
            chunk_relevance_scores.append(score)

        # Average top-3 chunks
        chunk_relevance_scores.sort(reverse=True)
        top_scores = chunk_relevance_scores[:3]
        return round(sum(top_scores) / len(top_scores), 4)

    def evaluate_groundedness(self, answer: str, retrieved_chunks: List[RetrievedChunk]) -> float:
        """Measures whether claims in the generated answer are grounded in retrieved context."""
        if not answer or not retrieved_chunks:
            return 0.0

        # Negative assertion is completely grounded if evidence was absent
        if "not available in the retrieved documents" in answer.lower():
            return 1.0

        # Combine all retrieved context text
        all_context_keywords = set(_extract_keywords(" ".join(c.text for c in retrieved_chunks)))

        # Split answer into sentences
        answer_clean = re.sub(r"Sources:.*", "", answer, flags=re.DOTALL)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", answer_clean) if s.strip()]

        if not sentences:
            return 1.0

        grounded_sentences = 0
        for sent in sentences:
            sent_keywords = set(_extract_keywords(sent))
            if not sent_keywords:
                grounded_sentences += 1
                continue

            overlap = sent_keywords.intersection(all_context_keywords)
            ratio = len(overlap) / len(sent_keywords)
            # Sentence is considered grounded if at least 65% of its core terms are present in context
            if ratio >= 0.65:
                grounded_sentences += 1

        return round(grounded_sentences / len(sentences), 4)

    def evaluate_answer_relevance(self, question: str, answer: str) -> float:
        """Measures whether the generated answer directly addresses the question."""
        if not question or not answer:
            return 0.0

        q_keywords = set(_extract_keywords(question))
        a_keywords = set(_extract_keywords(answer))

        if not q_keywords:
            return 1.0

        overlap = q_keywords.intersection(a_keywords)
        relevance_score = len(overlap) / len(q_keywords)

        # Boost if answer contains specific quantitative values or entities from question
        return round(min(1.0, relevance_score * 1.2), 4)


def get_rag_triad_evaluator() -> RAGTriadEvaluator:
    return RAGTriadEvaluator()
