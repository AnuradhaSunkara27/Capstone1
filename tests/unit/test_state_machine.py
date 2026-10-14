"""Unit tests for DynamoDB state machine transitions, optimistic locking, and idempotency."""

import pytest
from app.models import DocumentState, DocumentStatus
from app.storage.dynamodb import LocalDynamoDBStore, StateTransitionError


def test_state_machine_valid_transitions(tmp_path):
    store = LocalDynamoDBStore(state_file=str(tmp_path / "state.json"))
    doc = DocumentState(
        document_id="doc-123",
        filename="test.pdf",
        s3_key="documents/doc-123/test.pdf",
        status=DocumentStatus.QUEUED,
    )
    store.create_document(doc)

    # QUEUED -> PROCESSING
    p_state = store.update_status("doc-123", from_status=DocumentStatus.QUEUED, to_status=DocumentStatus.PROCESSING)
    assert p_state.status == DocumentStatus.PROCESSING

    # PROCESSING -> DONE
    d_state = store.update_status(
        "doc-123",
        from_status=DocumentStatus.PROCESSING,
        to_status=DocumentStatus.DONE,
        chunk_count=5,
        duration_seconds=1.2,
    )
    assert d_state.status == DocumentStatus.DONE
    assert d_state.chunk_count == 5
    assert d_state.completion_timestamp is not None


def test_state_machine_invalid_transition_rejected(tmp_path):
    store = LocalDynamoDBStore(state_file=str(tmp_path / "state.json"))
    doc = DocumentState(
        document_id="doc-456",
        filename="test.pdf",
        s3_key="documents/doc-456/test.pdf",
        status=DocumentStatus.QUEUED,
    )
    store.create_document(doc)

    # Attempting transition expecting PROCESSING when status is actually QUEUED
    with pytest.raises(StateTransitionError):
        store.update_status("doc-456", from_status=DocumentStatus.PROCESSING, to_status=DocumentStatus.DONE)
