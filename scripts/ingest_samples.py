"""Ingests the synthetic sample documents into the RAG pipeline."""

import logging
import sys
import uuid
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ingestion.pipeline import IngestionPipeline, get_ingestion_pipeline
from app.models import DocumentState, DocumentStatus
from app.storage.dynamodb import BaseStateStore, get_state_store
from app.storage.s3 import BaseStorageClient, get_storage_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ingest_samples")


def ingest_sample_documents():
    storage: BaseStorageClient = get_storage_client()
    state_store: BaseStateStore = get_state_store()
    pipeline: IngestionPipeline = get_ingestion_pipeline()

    sample_dir = Path("sample_data")
    pdf_files = list(sample_dir.glob("*.pdf"))

    if not pdf_files:
        logger.error("No sample PDF files found in sample_data/.")
        return

    logger.info(f"Found {len(pdf_files)} sample PDFs to ingest.")

    for pdf_path in pdf_files:
        filename = pdf_path.name
        content = pdf_path.read_bytes()

        # Deterministic document_id from filename for consistency
        doc_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, filename))
        s3_key = f"documents/{doc_id}/{filename}"

        # 1. Upload to storage
        storage.upload_file(content, s3_key, content_type="application/pdf")

        # 2. Register initial state
        doc_state = DocumentState(
            document_id=doc_id,
            filename=filename,
            s3_key=s3_key,
            file_size_bytes=len(content),
            status=DocumentStatus.QUEUED,
        )
        state_store.create_document(doc_state)

        # 3. Process through full ingestion pipeline
        logger.info(f"Processing '{filename}' ({doc_id})...")
        final_state = pipeline.process_document(doc_id)
        logger.info(
            f"Ingested '{filename}': Status={final_state.status.value}, "
            f"Chunks={final_state.chunk_count}, Entities={final_state.entity_count}, Duration={final_state.processing_duration_seconds}s"
        )


if __name__ == "__main__":
    ingest_sample_documents()
