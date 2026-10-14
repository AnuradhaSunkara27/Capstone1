"""Docling PDF parsing and layout understanding module.

Preserves:
- Document hierarchy (headings, sections)
- Paragraphs
- Tables (formatted as structured markdown tables)
- Page numbers and reading order
"""

import io
import logging
import re
from dataclasses import dataclass, field
from typing import List, Optional

logger = logging.getLogger(__name__)


@dataclass
class ParsedElement:
    element_type: str  # heading | paragraph | table | list_item
    text: str
    page_number: int = 1
    section: str = "General"
    level: int = 1  # For headings


@dataclass
class ParsedDocument:
    document_id: str
    filename: str
    elements: List[ParsedElement] = field(default_factory=list)
    raw_text: str = ""
    total_pages: int = 1


class DoclingParser:
    """PDF layout parser utilizing Docling when available with robust fallback."""

    def __init__(self):
        self._docling_available = False
        try:
            import docling  # type: ignore
            from docling.document_converter import DocumentConverter  # type: ignore
            self._converter = DocumentConverter()
            self._docling_available = True
            logger.info("Docling native document converter loaded successfully.")
        except Exception:
            logger.info("Docling native package not installed or in lightweight mode; using native layout engine.")

    def parse_bytes(self, file_bytes: bytes, document_id: str, filename: str) -> ParsedDocument:
        """Parses PDF bytes into structured ParsedDocument with page and section preservation."""
        if self._docling_available:
            try:
                return self._parse_with_docling(file_bytes, document_id, filename)
            except Exception as e:
                logger.warning(f"Docling parsing raised error ({e}), falling back to layout engine.")

        return self._parse_with_layout_engine(file_bytes, document_id, filename)

    def _parse_with_docling(self, file_bytes: bytes, document_id: str, filename: str) -> ParsedDocument:
        from docling.datamodel.base_models import DocumentStream  # type: ignore

        stream = DocumentStream(name=filename, stream=io.BytesIO(file_bytes))
        conv_res = self._converter.convert(stream)
        doc = conv_res.document

        elements: List[ParsedElement] = []
        current_section = "Introduction"
        max_page = 1

        for item in doc.iterate_items():
            text = str(item.text).strip()
            if not text:
                continue

            page_no = getattr(item, "page_no", 1) or 1
            max_page = max(max_page, page_no)
            label = getattr(item, "label", "paragraph").lower()

            if "heading" in label or "title" in label or "header" in label:
                current_section = text
                elements.append(
                    ParsedElement(
                        element_type="heading",
                        text=text,
                        page_number=page_no,
                        section=current_section,
                        level=getattr(item, "level", 1) or 1,
                    )
                )
            elif "table" in label:
                table_md = getattr(item, "export_to_markdown", lambda: text)()
                elements.append(
                    ParsedElement(
                        element_type="table",
                        text=table_md,
                        page_number=page_no,
                        section=current_section,
                    )
                )
            else:
                elements.append(
                    ParsedElement(
                        element_type="paragraph",
                        text=text,
                        page_number=page_no,
                        section=current_section,
                    )
                )

        full_text = "\n\n".join(e.text for e in elements)
        return ParsedDocument(
            document_id=document_id,
            filename=filename,
            elements=elements,
            raw_text=full_text,
            total_pages=max_page,
        )

    def _parse_with_layout_engine(self, file_bytes: bytes, document_id: str, filename: str) -> ParsedDocument:
        """Intelligent layout-aware parser that extracts pages, headings, tables, and paragraphs."""
        # Check if bytes contain text stream or markers
        raw_decoded = ""
        try:
            # Try utf-8 / latin-1 extraction
            raw_decoded = file_bytes.decode("utf-8", errors="ignore")
        except Exception:
            raw_decoded = str(file_bytes)

        # 1. Look for PDF stream objects (each page has its own content stream in valid PDFs)
        stream_blocks = re.findall(r"stream\s*\r?\n(.*?)\r?\nendstream", raw_decoded, re.DOTALL)
        if stream_blocks:
            pages_raw = []
            for block in stream_blocks:
                tokens = re.findall(r"\(([^)]+)\)\s*(?:Tj|'|\")", block)
                if tokens:
                    pages_raw.append("\n".join(tokens))
                else:
                    pages_raw.append(block)
        elif "\x0c" in raw_decoded:  # Form feed
            pages_raw = raw_decoded.split("\x0c")
        elif re.search(r"---+\s*Page\s+\d+\s*---+", raw_decoded, re.IGNORECASE):
            pages_raw = re.split(r"---+\s*Page\s+\d+\s*---+", raw_decoded, flags=re.IGNORECASE)
        else:
            # Fallback: clean ASCII printable chunks
            printable = "".join(c if (c.isprintable() or c in "\n\t") else " " for c in raw_decoded)
            pages_raw = [printable]

        elements: List[ParsedElement] = []
        current_section = "Overview"
        page_num = 1

        for raw_page in pages_raw:
            lines = raw_page.split("\n")
            in_table = False
            table_lines: List[str] = []

            for line in lines:
                s_line = line.strip()
                if not s_line:
                    if in_table and table_lines:
                        elements.append(
                            ParsedElement(
                                element_type="table",
                                text="\n".join(table_lines),
                                page_number=page_num,
                                section=current_section,
                            )
                        )
                        table_lines = []
                        in_table = False
                    continue

                # Table row detection (markdown table '|' or tab-separated columns)
                if s_line.startswith("|") and s_line.endswith("|") or "\t" in s_line:
                    in_table = True
                    table_lines.append(s_line)
                    continue
                elif in_table:
                    # Flush table
                    elements.append(
                        ParsedElement(
                            element_type="table",
                            text="\n".join(table_lines),
                            page_number=page_num,
                            section=current_section,
                        )
                    )
                    table_lines = []
                    in_table = False

                # Heading detection:
                # Matches "# Header", "SECTION 1.0", "SECTION 1.0 - TITLE", "ARTICLE II:", or short title-case lines
                heading_match = re.match(
                    r"^(?:#{1,4}\s+|[0-9]{1,2}\.[0-9]{0,2}\s+|ARTICLE\s+[IVXLCDM0-9]+[:\s-]|SECTION\s+[0-9]+(?:\.[0-9]+)?[:\s-]|CHAPTER\s+[0-9]+[:\s-])\s*(.*)",
                    s_line,
                    re.IGNORECASE,
                )
                is_all_caps_title = s_line.isupper() and 4 < len(s_line) < 80 and not s_line.endswith(".")

                if heading_match or is_all_caps_title:
                    clean_heading = heading_match.group(1).strip() if (heading_match and heading_match.group(1)) else s_line
                    if clean_heading:
                        current_section = clean_heading
                    elements.append(
                        ParsedElement(
                            element_type="heading",
                            text=s_line,
                            page_number=page_num,
                            section=current_section,
                        )
                    )
                else:
                    elements.append(
                        ParsedElement(
                            element_type="paragraph",
                            text=s_line,
                            page_number=page_num,
                            section=current_section,
                        )
                    )

            if in_table and table_lines:
                elements.append(
                    ParsedElement(
                        element_type="table",
                        text="\n".join(table_lines),
                        page_number=page_num,
                        section=current_section,
                    )
                )

            page_num += 1

        # Consolidate raw text
        full_text = "\n\n".join(e.text for e in elements)
        total_pages = max(1, page_num - 1)

        return ParsedDocument(
            document_id=document_id,
            filename=filename,
            elements=elements,
            raw_text=full_text,
            total_pages=total_pages,
        )
