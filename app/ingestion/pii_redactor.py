"""PII Detection and Redaction Layer.

Redacts emails, phone numbers, SSNs, credit cards, IP addresses, and names
with standard placeholders like [REDACTED_EMAIL], [REDACTED_PHONE].
Modular architecture allows plugging in alternative providers (e.g., Presidio, AWS Comprehend).
"""

import logging
import re
from abc import ABC, abstractmethod
from typing import List, Tuple
from app.models import Chunk

logger = logging.getLogger(__name__)


class BasePIIProvider(ABC):
    """Abstract interface for PII redaction engines."""

    @abstractmethod
    def redact(self, text: str) -> Tuple[str, List[str]]:
        """Redacts sensitive PII from text, returning (redacted_text, detected_types)."""
        pass


class RegexPIIProvider(BasePIIProvider):
    """Production regex-based PII detector and redactor with high-precision patterns."""

    def __init__(self):
        # Email pattern
        self.email_pattern = re.compile(
            r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"
        )
        # Phone numbers: US, international formats (+1-555-123-4567, (555) 123-4567, 555.123.4567)
        self.phone_pattern = re.compile(
            r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"
        )
        # US SSN (XXX-XX-XXXX)
        self.ssn_pattern = re.compile(
            r"\b\d{3}-\d{2}-\d{4}\b"
        )
        # Credit Card numbers (13-16 digits with dashes or spaces)
        self.credit_card_pattern = re.compile(
            r"\b(?:4[0-9]{12}(?:[0-9]{3})?|5[1-5][0-9]{14}|3[47][0-9]{13}|3(?:0[0-5]|[68][0-9])[0-9]{11}|6(?:011|5[0-9]{2})[0-9]{12})\b"
            r"|\b(?:\d{4}[-\s]){3}\d{4}\b"
        )
        # IPv4 addresses
        self.ip_pattern = re.compile(
            r"\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b"
        )
        # Name pattern with title prefixes (Mr., Ms., Dr., Attorney, Judge, Patient, etc.)
        self.title_name_pattern = re.compile(
            r"\b(?:Mr\.|Mrs\.|Ms\.|Dr\.|Prof\.|Judge|Attorney|Patient|Client|Senator)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b"
        )

    def redact(self, text: str) -> Tuple[str, List[str]]:
        detected_types: List[str] = []
        redacted = text

        if self.email_pattern.search(redacted):
            detected_types.append("EMAIL")
            redacted = self.email_pattern.sub("[REDACTED_EMAIL]", redacted)

        if self.ssn_pattern.search(redacted):
            detected_types.append("SSN")
            redacted = self.ssn_pattern.sub("[REDACTED_SSN]", redacted)

        if self.credit_card_pattern.search(redacted):
            detected_types.append("CREDIT_CARD")
            redacted = self.credit_card_pattern.sub("[REDACTED_CREDIT_CARD]", redacted)

        if self.phone_pattern.search(redacted):
            detected_types.append("PHONE")
            redacted = self.phone_pattern.sub("[REDACTED_PHONE]", redacted)

        if self.ip_pattern.search(redacted):
            detected_types.append("IP_ADDRESS")
            redacted = self.ip_pattern.sub("[REDACTED_IP]", redacted)

        if self.title_name_pattern.search(redacted):
            detected_types.append("NAME")
            redacted = self.title_name_pattern.sub("[REDACTED_NAME]", redacted)

        return redacted, list(set(detected_types))


class PIIRedactor:
    """Orchestrates PII redaction on chunks and text passages."""

    def __init__(self, provider: BasePIIProvider | None = None):
        self.provider = provider or RegexPIIProvider()

    def redact_chunk(self, chunk: Chunk) -> Chunk:
        """Redacts PII from a chunk, preserving raw_text internally if needed."""
        redacted_text, detected_types = self.provider.redact(chunk.text)
        chunk.text = redacted_text
        if detected_types:
            chunk.metadata.is_pii_redacted = True
            chunk.metadata.redacted_types = detected_types
            logger.debug(f"Redacted {detected_types} from chunk {chunk.chunk_id}")
        return chunk

    def redact_text(self, text: str) -> str:
        """Utility for redacting standalone text strings."""
        redacted, _ = self.provider.redact(text)
        return redacted


def get_pii_redactor() -> PIIRedactor:
    return PIIRedactor()
