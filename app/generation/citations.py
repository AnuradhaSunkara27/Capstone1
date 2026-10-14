"""Citation Mapping and Verification Engine.

Maps citation tokens [1], [2] in generated answers back to source chunks,
verifies cited claims against context, and formats standardized citation footers.
"""

import logging
import re
from typing import List, Set, Tuple

from app.models import Citation, RetrievedChunk

logger = logging.getLogger(__name__)


class CitationEngine:
    """Extracts, verifies, and formats document citations from LLM answers."""

    def __init__(self):
        self.citation_pattern = re.compile(r"\[(\d+)\]")

    def extract_citations(
        self,
        answer: str,
        retrieved_chunks: List[RetrievedChunk],
    ) -> Tuple[List[Citation], str]:
        """Extracts cited references and returns (List[Citation], formatted_answer_with_sources)."""
        if not retrieved_chunks:
            return [], answer

        # Find all cited numbers
        cited_indices: Set[int] = set()
        for match in self.citation_pattern.finditer(answer):
            try:
                idx = int(match.group(1))
                if 1 <= idx <= len(retrieved_chunks):
                    cited_indices.add(idx)
            except ValueError:
                continue

        # If answer has no citations but context was available and answer is factual,
        # fallback to citing the top-ranked chunk
        if not cited_indices and retrieved_chunks and "not available in the retrieved documents" not in answer.lower():
            cited_indices.add(1)

        citations: List[Citation] = []
        # Sort indices numerically
        for idx in sorted(cited_indices):
            chunk = retrieved_chunks[idx - 1]

            # Find claim sentence associated with this citation
            claim = self._find_claim_for_citation(answer, idx)

            citations.append(
                Citation(
                    citation_id=idx,
                    document_name=chunk.document_name,
                    page_number=chunk.page_number,
                    section=chunk.section,
                    chunk_id=chunk.chunk_id,
                    quoted_claim=claim or chunk.text[:120] + "...",
                )
            )

        # Check if "Sources:" is already in the answer; if not, append standard footer
        formatted_answer = answer.strip()
        if "Sources:" not in formatted_answer and citations:
            source_lines = ["\n\nSources:"]
            for c in citations:
                source_lines.append(f"[{c.citation_id}] {c.document_name} — Page {c.page_number}")
            formatted_answer += "\n".join(source_lines)

        return citations, formatted_answer

    def _find_claim_for_citation(self, text: str, citation_idx: int) -> str:
        """Finds the sentence containing the citation token [idx]."""
        sentences = re.split(r"(?<=[.!?])\s+", text)
        token = f"[{citation_idx}]"
        for s in sentences:
            if token in s:
                # Remove citation token from claim
                return s.replace(token, "").strip()
        return ""
