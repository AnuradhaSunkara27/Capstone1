"""Document loader with format validation, magic byte checks, and storage retrieval."""

import logging
from typing import Tuple
from app.config import settings
from app.storage.s3 import BaseStorageClient, get_storage_client

logger = logging.getLogger(__name__)

PDF_MAGIC_BYTES = b"%PDF-"


class DocumentValidationError(Exception):
    """Raised when an uploaded document fails size, extension, or format validation."""
    pass


class DocumentLoader:
    """Handles raw document retrieval and validation before ingestion processing."""

    def __init__(self, storage_client: BaseStorageClient | None = None):
        self.storage = storage_client or get_storage_client()

    def validate_file(self, filename: str, file_bytes: bytes) -> None:
        """Validates file extension, maximum file size, and magic bytes."""
        if not filename:
            raise DocumentValidationError("Filename cannot be empty.")

        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in settings.ALLOWED_EXTENSIONS:
            raise DocumentValidationError(
                f"Unsupported file extension '{ext}'. Allowed extensions: {settings.ALLOWED_EXTENSIONS}"
            )

        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if len(file_bytes) > max_bytes:
            raise DocumentValidationError(
                f"File size ({len(file_bytes)} bytes) exceeds configured limit of {settings.MAX_UPLOAD_SIZE_MB} MB."
            )

        if len(file_bytes) < 5 or not file_bytes.startswith(PDF_MAGIC_BYTES):
            raise DocumentValidationError(
                "Invalid PDF format: file missing standard '%PDF-' magic byte header."
            )

    def load_document(self, s3_key: str) -> bytes:
        """Fetches document bytes from storage."""
        logger.debug(f"Fetching document with key '{s3_key}' from storage")
        return self.storage.download_file(s3_key)
