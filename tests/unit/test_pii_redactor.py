"""Unit tests for PII detection and redaction."""

from app.ingestion.pii_redactor import PIIRedactor, RegexPIIProvider
from app.models import Chunk, ChunkMetadata


def test_pii_redaction_email_phone_ssn():
    redactor = PIIRedactor(RegexPIIProvider())
    text = (
        "Client Jane Doe can be reached at jane.doe@example.com or phone +1-555-839-2041. "
        "Her SSN is 000-12-3456 and IP is 192.168.1.50."
    )
    redacted = redactor.redact_text(text)

    assert "[REDACTED_EMAIL]" in redacted
    assert "jane.doe@example.com" not in redacted
    assert "[REDACTED_PHONE]" in redacted
    assert "555-839-2041" not in redacted
    assert "[REDACTED_SSN]" in redacted
    assert "000-12-3456" not in redacted
    assert "[REDACTED_IP]" in redacted
    assert "192.168.1.50" not in redacted


def test_chunk_pii_redaction_metadata_flag():
    redactor = PIIRedactor()
    chunk = Chunk(
        chunk_id="c1",
        text="Contact Attorney Vance at 555-234-5678.",
        metadata=ChunkMetadata(
            document_id="d1",
            document_name="file.pdf",
            page_number=1,
            section="General",
            chunk_id="c1",
            source="source",
        ),
    )

    redacted_chunk = redactor.redact_chunk(chunk)
    assert redacted_chunk.metadata.is_pii_redacted is True
    assert "PHONE" in redacted_chunk.metadata.redacted_types
    assert "[REDACTED_PHONE]" in redacted_chunk.text
