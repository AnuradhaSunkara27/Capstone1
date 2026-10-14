"""Integration tests for background worker task loop, idempotency, and DLQ handling."""

import io
from app.ingestion.pipeline import get_ingestion_pipeline
from app.models import DocumentState, DocumentStatus
from app.storage.dynamodb import get_state_store
from app.storage.s3 import get_storage_client
from app.workers.ingestion_worker import IngestionWorker
from app.workers.tasks import QueueMessage, get_queue
from scripts.generate_sample_pdfs import create_minimal_pdf


def test_worker_end_to_end_ingestion():
    storage = get_storage_client()
    state_store = get_state_store()
    queue = get_queue()

    doc_id = "test-worker-doc-1"
    filename = "worker_test.pdf"
    s3_key = f"documents/{doc_id}/{filename}"

    # 1. Upload dummy file & register state
    pdf_bytes = create_minimal_pdf(["SECTION 1.0 - WORKER ARCHITECTURE\nWorker processes asynchronous messages."])
    storage.upload_file(pdf_bytes, s3_key)

    doc_state = DocumentState(
        document_id=doc_id,
        filename=filename,
        s3_key=s3_key,
        status=DocumentStatus.QUEUED,
    )
    state_store.create_document(doc_state)

    # 2. Enqueue message
    queue.send_message(doc_id)

    # 3. Run worker for one iteration
    worker = IngestionWorker(queue=queue, state_store=state_store)
    worker.run(once=True)

    # 4. Verify document transitioned to DONE
    updated = state_store.get_document(doc_id)
    assert updated is not None
    assert updated.status == DocumentStatus.DONE
    assert updated.chunk_count >= 1


def test_worker_dlq_on_exceeded_retries():
    state_store = get_state_store()
    queue = get_queue()

    doc_id = "failing-doc-dlq"
    state_store.create_document(
        DocumentState(
            document_id=doc_id,
            filename="missing.pdf",
            s3_key="missing.pdf",
            status=DocumentStatus.QUEUED,
        )
    )

    worker = IngestionWorker(queue=queue, state_store=state_store, max_retries=2)

    # Simulate message with receive_count exceeding max_retries
    poison_msg = QueueMessage(
        message_id="m1",
        document_id=doc_id,
        receipt_handle="rh1",
        receive_count=3,
    )

    success = worker.process_single_message(poison_msg)
    assert success is False

    # Document state should be marked FAILED
    doc = state_store.get_document(doc_id)
    assert doc.status == DocumentStatus.FAILED
    assert "Exceeded max retries" in doc.error_message
