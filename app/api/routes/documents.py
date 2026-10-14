"""Document Ingestion API routes."""

import logging
import uuid
from typing import Optional
from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.api.dependencies import (
    GraphStoreDep,
    LoaderDep,
    QueueDep,
    StateStoreDep,
    StorageDep,
    VectorStoreDep,
)
from app.ingestion.loader import DocumentValidationError
from app.models import (
    DocumentDeleteResponse,
    DocumentRetryResponse,
    DocumentState,
    DocumentStatus,
    DocumentUploadResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Document Ingestion"])


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload PDF for Asynchronous Ingestion",
)
async def upload_document(
    file: UploadFile = File(...),
    loader: LoaderDep = None,  # type: ignore
    storage: StorageDep = None,  # type: ignore
    state_store: StateStoreDep = None,  # type: ignore
    queue: QueueDep = None,  # type: ignore
):
    """Uploads a PDF document to storage and enqueues an asynchronous processing task."""
    try:
        content = await file.read()
        loader.validate_file(file.filename or "", content)
    except DocumentValidationError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        logger.error(f"Upload read error: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to read file.")

    document_id = str(uuid.uuid4())
    s3_key = f"documents/{document_id}/{file.filename}"

    # 1. Store raw file
    try:
        storage.upload_file(content, s3_key, content_type="application/pdf")
    except Exception as e:
        logger.error(f"Storage upload failed for {document_id}: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Storage service failure.")

    # 2. Register initial QUEUED state
    doc_state = DocumentState(
        document_id=document_id,
        filename=file.filename or "unknown.pdf",
        s3_key=s3_key,
        file_size_bytes=len(content),
        status=DocumentStatus.QUEUED,
    )
    state_store.create_document(doc_state)

    # 3. Enqueue task for distributed ECS workers
    try:
        queue.send_message(document_id=document_id)
    except Exception as e:
        logger.error(f"Failed to enqueue task for {document_id}: {e}")
        # Note: Document remains in QUEUED state and can be retried

    logger.info(f"Document {document_id} registered and queued successfully.")
    return DocumentUploadResponse(
        document_id=document_id,
        filename=doc_state.filename,
        status=DocumentStatus.QUEUED,
        upload_timestamp=doc_state.upload_timestamp,
        message="Document uploaded and queued for asynchronous ingestion.",
    )


@router.get(
    "/{document_id}",
    response_model=DocumentState,
    summary="Get Document Processing State",
)
def get_document_status(document_id: str, state_store: StateStoreDep):
    """Retrieves document metadata, current lifecycle state, error details, and metrics."""
    doc = state_store.get_document(document_id)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with ID '{document_id}' not found.",
        )
    return doc


@router.post(
    "/{document_id}/retry",
    response_model=DocumentRetryResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry Failed Document Ingestion",
)
def retry_document_ingestion(
    document_id: str,
    state_store: StateStoreDep,
    queue: QueueDep,
):
    """Retries a failed document ingestion task."""
    doc = state_store.get_document(document_id)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        )

    if doc.status == DocumentStatus.DONE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document '{document_id}' has already been processed successfully.",
        )

    state_store.increment_retry(document_id)
    queue.send_message(document_id=document_id)

    return DocumentRetryResponse(
        document_id=document_id,
        status=DocumentStatus.RETRYING,
        message="Document retry task enqueued.",
    )


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    summary="Delete Document and Associated Indexes",
)
def delete_document(
    document_id: str,
    storage: StorageDep,
    state_store: StateStoreDep,
    vector_store: VectorStoreDep,
    graph_store: GraphStoreDep,
):
    """Purges raw file from storage, vector chunks from Pinecone, graph relations from Neo4j, and state."""
    doc = state_store.get_document(document_id)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        )

    # 1. Delete vector index records
    vector_store.delete_by_document(document_id)

    # 2. Delete graph nodes and relationships
    graph_store.delete_document_graph(document_id)

    # 3. Delete raw storage file
    storage.delete_file(doc.s3_key)

    # 4. Delete state store record
    state_store.delete_document(document_id)

    logger.info(f"Document {document_id} and all related indexes successfully deleted.")
    return DocumentDeleteResponse(
        document_id=document_id,
        deleted=True,
        message=f"Document '{doc.filename}' ({document_id}) and all indexed representations were deleted.",
    )
