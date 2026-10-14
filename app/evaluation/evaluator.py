"""RAG Evaluation Harness CLI.

Runs the golden evaluation dataset across Legal, Pharma, and Tech domains.
Computes:
- Precision@5, Recall@5, MRR
- RAG Triad: Context Relevance, Groundedness (Faithfulness), Answer Relevance
- End-to-end execution latency

Usage:
  python -m app.evaluation.evaluator
"""

import logging
import sys
import time
from typing import List, Optional

from app.evaluation.dataset import get_evaluation_dataset
from app.evaluation.metrics import mean_reciprocal_rank, precision_at_k, recall_at_k
from app.evaluation.rag_triad import RAGTriadEvaluator, get_rag_triad_evaluator
from app.generation.citations import CitationEngine
from app.generation.llm import BaseLLM, get_llm
from app.generation.prompt_builder import PromptBuilder
from app.models import EvaluationResult, EvaluationSummary, GoldenTestCase
from app.retrieval.hybrid_search import HybridRetriever, get_hybrid_retriever

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("evaluator")


class RAGEvaluationRunner:
    """Executes evaluation across golden datasets and aggregates benchmarks."""

    def __init__(
        self,
        retriever: Optional[HybridRetriever] = None,
        llm: Optional[BaseLLM] = None,
        triad_evaluator: Optional[RAGTriadEvaluator] = None,
    ):
        self.retriever = retriever or get_hybrid_retriever()
        self.llm = llm or get_llm()
        self.triad_evaluator = triad_evaluator or get_rag_triad_evaluator()
        self.prompt_builder = PromptBuilder()
        self.citation_engine = CitationEngine()

    def evaluate_test_case(self, case: GoldenTestCase, top_k: int = 5) -> EvaluationResult:
        """Evaluates a single test case end-to-end."""
        start_time = time.perf_counter()

        # 1. Retrieval
        retrieved_chunks = self.retriever.search(query=case.question, top_k=top_k)

        # 2. Prompt Generation & LLM Answer
        prompt = self.prompt_builder.build_user_prompt(case.question, retrieved_chunks)
        raw_answer = self.llm.generate(prompt, self.prompt_builder.system_prompt)
        citations, formatted_answer = self.citation_engine.extract_citations(raw_answer, retrieved_chunks)

        latency = round(time.perf_counter() - start_time, 4)

        # 3. Compute Metrics
        p_at_k = precision_at_k(retrieved_chunks, case.expected_sources, k=top_k)
        r_at_k = recall_at_k(retrieved_chunks, case.expected_sources, k=top_k)
        mrr = mean_reciprocal_rank(retrieved_chunks, case.expected_sources)

        context_rel = self.triad_evaluator.evaluate_context_relevance(case.question, retrieved_chunks)
        groundedness = self.triad_evaluator.evaluate_groundedness(formatted_answer, retrieved_chunks)
        answer_rel = self.triad_evaluator.evaluate_answer_relevance(case.question, formatted_answer)

        return EvaluationResult(
            test_case_id=case.id,
            domain=case.domain,
            question=case.question,
            precision_at_k=p_at_k,
            recall_at_k=r_at_k,
            mrr=mrr,
            context_relevance=context_rel,
            groundedness=groundedness,
            answer_relevance=answer_rel,
            latency_seconds=latency,
        )

    def run_all(self, test_cases: Optional[List[GoldenTestCase]] = None, top_k: int = 5) -> EvaluationSummary:
        """Executes full evaluation suite and returns aggregate summary."""
        cases = test_cases or get_evaluation_dataset()
        results: List[EvaluationResult] = []

        for case in cases:
            res = self.evaluate_test_case(case, top_k=top_k)
            results.append(res)

        total = len(results)
        if total == 0:
            return EvaluationSummary(
                total_cases=0,
                mean_precision_at_k=0.0,
                mean_recall_at_k=0.0,
                mean_mrr=0.0,
                mean_context_relevance=0.0,
                mean_groundedness=0.0,
                mean_answer_relevance=0.0,
                avg_latency_seconds=0.0,
                results=[],
            )

        mean_p = round(sum(r.precision_at_k for r in results) / total, 4)
        mean_r = round(sum(r.recall_at_k for r in results) / total, 4)
        mean_mrr = round(sum(r.mrr for r in results) / total, 4)
        mean_c_rel = round(sum(r.context_relevance for r in results) / total, 4)
        mean_grd = round(sum(r.groundedness for r in results) / total, 4)
        mean_a_rel = round(sum(r.answer_relevance for r in results) / total, 4)
        avg_lat = round(sum(r.latency_seconds for r in results) / total, 4)

        return EvaluationSummary(
            total_cases=total,
            mean_precision_at_k=mean_p,
            mean_recall_at_k=mean_r,
            mean_mrr=mean_mrr,
            mean_context_relevance=mean_c_rel,
            mean_groundedness=mean_grd,
            mean_answer_relevance=mean_a_rel,
            avg_latency_seconds=avg_lat,
            results=results,
        )


def print_evaluation_report(summary: EvaluationSummary):
    """Outputs structured tabular evaluation report."""
    print("\n" + "=" * 92)
    print("           DISTRIBUTED RAG PIPELINE EVALUATION REPORT")
    print("=" * 92)
    print(
        f"{'Case ID':<10} | {'Domain':<8} | {'P@5':<6} | {'R@5':<6} | {'MRR':<6} | {'Ctx Rel':<8} | {'Grounded':<8} | {'Ans Rel':<8} | {'Lat (s)':<6}"
    )
    print("-" * 92)

    for r in summary.results:
        print(
            f"{r.test_case_id:<10} | {r.domain:<8} | {r.precision_at_k:<6.2f} | {r.recall_at_k:<6.2f} | {r.mrr:<6.2f} | "
            f"{r.context_relevance:<8.2f} | {r.groundedness:<8.2f} | {r.answer_relevance:<8.2f} | {r.latency_seconds:<6.3f}"
        )

    print("=" * 92)
    print("AGGREGATE BENCHMARK METRICS (N = {}):".format(summary.total_cases))
    print(f"  * Precision@5:        {summary.mean_precision_at_k:.4f}")
    print(f"  * Recall@5:           {summary.mean_recall_at_k:.4f}")
    print(f"  * Mean Reciprocal Rank: {summary.mean_mrr:.4f}")
    print(f"  * Context Relevance:  {summary.mean_context_relevance:.4f}")
    print(f"  * Groundedness:       {summary.mean_groundedness:.4f}")
    print(f"  * Answer Relevance:   {summary.mean_answer_relevance:.4f}")
    print(f"  * Average Latency:    {summary.avg_latency_seconds:.4f} s")
    print("=" * 92 + "\n")


def main():
    runner = RAGEvaluationRunner()
    summary = runner.run_all()
    print_evaluation_report(summary)


if __name__ == "__main__":
    main()
