"""Structure-aware semantic chunker.

Preserves:
- Section boundaries (never merges disparate sections)
- Sentence integrity (splits at sentence boundaries instead of arbitrary character cuts)
- Page references and source relationships
- Configurable chunk size and overlap via settings
"""

import logging
import re
from typing import List, Optional
from app.config import settings
from app.ingestion.parser import ParsedDocument, ParsedElement
from app.models import Chunk, ChunkMetadata

logger = logging.getLogger(__name__)

SENTENCE_SPLIT_REGEX = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")


class SemanticChunker:
    """Structure-aware chunker that respects document hierarchy and sentence boundaries."""

    def __init__(
        self,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ):
        self.chunk_size = chunk_size or settings.CHUNK_SIZE
        self.chunk_overlap = chunk_overlap or settings.CHUNK_OVERLAP

    def _split_into_sentences(self, text: str) -> List[str]:
        """Splits paragraph or table text into natural sentences."""
        stripped = text.strip()
        if not stripped:
            return []
        parts = SENTENCE_SPLIT_REGEX.split(stripped)
        return [p.strip() for p in parts if p.strip()]

    def chunk_document(self, parsed_doc: ParsedDocument) -> List[Chunk]:
        """Chunks a parsed document preserving page numbers and section boundaries."""
        chunks: List[Chunk] = []
        chunk_index = 0

        # Group elements by (section, page_number)
        current_section = "General"
        current_page = 1
        buffer_sentences: List[str] = []
        buffer_len = 0

        def flush_buffer():
            nonlocal chunk_index, buffer_sentences, buffer_len
            if not buffer_sentences:
                return

            chunk_text = " ".join(buffer_sentences)
            chunk_id = f"{parsed_doc.document_id}_p{current_page}_c{chunk_index:04d}"

            meta = ChunkMetadata(
                document_id=parsed_doc.document_id,
                document_name=parsed_doc.filename,
                page_number=current_page,
                section=current_section,
                chunk_id=chunk_id,
                source=f"{parsed_doc.filename}#page={current_page}&section={current_section}",
                char_start=0,
                char_end=len(chunk_text),
            )

            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    text=chunk_text,
                    raw_text=chunk_text,
                    metadata=meta,
                )
            )
            chunk_index += 1

            # Keep overlap sentences for the next chunk
            overlap_sentences: List[str] = []
            overlap_len = 0
            for s in reversed(buffer_sentences):
                if overlap_len + len(s) + 1 <= self.chunk_overlap:
                    overlap_sentences.insert(0, s)
                    overlap_len += len(s) + 1
                else:
                    break

            buffer_sentences = overlap_sentences
            buffer_len = overlap_len

        for el in parsed_doc.elements:
            # When section or page changes, flush existing buffer to preserve boundary
            if el.section != current_section or el.page_number != current_page:
                flush_buffer()
                current_section = el.section
                current_page = el.page_number
                buffer_sentences = []
                buffer_len = 0

            # For tables, keep whole table intact if possible
            if el.element_type == "table":
                flush_buffer()
                table_chunk_id = f"{parsed_doc.document_id}_p{el.page_number}_t{chunk_index:04d}"
                chunks.append(
                    Chunk(
                        chunk_id=table_chunk_id,
                        text=el.text,
                        raw_text=el.text,
                        metadata=ChunkMetadata(
                            document_id=parsed_doc.document_id,
                            document_name=parsed_doc.filename,
                            page_number=el.page_number,
                            section=f"{el.section} [Table]",
                            chunk_id=table_chunk_id,
                            source=f"{parsed_doc.filename}#page={el.page_number}&section={el.section}",
                        ),
                    )
                )
                chunk_index += 1
                continue

            sentences = self._split_into_sentences(el.text)
            for sentence in sentences:
                s_len = len(sentence)

                if buffer_len + s_len + 1 > self.chunk_size and buffer_sentences:
                    flush_buffer()

                buffer_sentences.append(sentence)
                buffer_len += s_len + 1

        flush_buffer()
        logger.info(
            f"Chunked document '{parsed_doc.filename}' ({parsed_doc.document_id}) into {len(chunks)} semantic chunks"
        )
        return chunks
