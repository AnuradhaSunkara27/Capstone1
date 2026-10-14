"""Unit tests for semantic chunker and layout parser."""

from app.ingestion.chunker import SemanticChunker
from app.ingestion.parser import ParsedDocument, ParsedElement


def test_chunker_preserves_section_boundaries():
    elements = [
        ParsedElement(element_type="heading", text="Section 1: Introduction", page_number=1, section="Section 1"),
        ParsedElement(element_type="paragraph", text="This is the first sentence. Here is another thought.", page_number=1, section="Section 1"),
        ParsedElement(element_type="heading", text="Section 2: Legal Terms", page_number=2, section="Section 2"),
        ParsedElement(element_type="paragraph", text="This is a completely separate clause with legal obligations.", page_number=2, section="Section 2"),
    ]
    doc = ParsedDocument(document_id="doc1", filename="contract.pdf", elements=elements)

    chunker = SemanticChunker(chunk_size=200, chunk_overlap=30)
    chunks = chunker.chunk_document(doc)

    assert len(chunks) >= 2
    # Verify section boundary preservation: chunks from section 1 and 2 don't mix
    sec1_chunks = [c for c in chunks if c.metadata.section == "Section 1"]
    sec2_chunks = [c for c in chunks if c.metadata.section == "Section 2"]
    assert len(sec1_chunks) >= 1
    assert len(sec2_chunks) >= 1
    assert sec1_chunks[0].metadata.page_number == 1
    assert sec2_chunks[0].metadata.page_number == 2


def test_chunker_keeps_tables_intact():
    table_text = "| Col 1 | Col 2 |\n|---|---|\n| Val A | Val B |"
    elements = [
        ParsedElement(element_type="paragraph", text="Introductory sentence.", page_number=1, section="Summary"),
        ParsedElement(element_type="table", text=table_text, page_number=1, section="Summary"),
    ]
    doc = ParsedDocument(document_id="doc2", filename="report.pdf", elements=elements)

    chunker = SemanticChunker(chunk_size=100)
    chunks = chunker.chunk_document(doc)

    table_chunk = next(c for c in chunks if "Table" in c.metadata.section or "| Col 1 |" in c.text)
    assert "| Val A | Val B |" in table_chunk.text
