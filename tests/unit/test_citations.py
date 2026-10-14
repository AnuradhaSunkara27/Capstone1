"""Unit tests for citation mapping and extraction."""

from app.generation.citations import CitationEngine
from app.models import RetrievedChunk


def test_citation_mapping_and_footer():
    engine = CitationEngine()
    chunks = [
        RetrievedChunk(
            chunk_id="chk1",
            document_id="doc1",
            document_name="contract.pdf",
            page_number=12,
            section="Termination",
            text="The contract specifies a 30-day termination period.",
            score=0.95,
            source_engine="hybrid",
            source="contract.pdf#page=12",
        ),
        RetrievedChunk(
            chunk_id="chk2",
            document_id="doc2",
            document_name="agreement.pdf",
            page_number=7,
            section="Liability",
            text="Maximum liability cap is $1,000,000.",
            score=0.85,
            source_engine="hybrid",
            source="agreement.pdf#page=7",
        ),
    ]

    llm_output = "The contract specifies a 30-day termination period [1]. The liability cap is fixed [2]."
    citations, formatted_answer = engine.extract_citations(llm_output, chunks)

    assert len(citations) == 2
    assert citations[0].document_name == "contract.pdf"
    assert citations[0].page_number == 12
    assert citations[1].document_name == "agreement.pdf"
    assert citations[1].page_number == 7

    assert "Sources:" in formatted_answer
    assert "[1] contract.pdf — Page 12" in formatted_answer
    assert "[2] agreement.pdf — Page 7" in formatted_answer
