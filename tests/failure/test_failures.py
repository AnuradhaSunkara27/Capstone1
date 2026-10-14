"""Failure scenario tests: corrupt files, external service crashes, duplicate inputs, and malformed requests."""

import io
import pytest
from unittest.mock import MagicMock
from app.ingestion.loader import DocumentLoader, DocumentValidationError
from app.ingestion.pipeline import IngestionPipeline
from app.models import DocumentState, DocumentStatus
from app.storage.dynamodb import get_state_store
from app.storage.s3 import get_storage_client


def test_invalid_pdf_rejected_by_loader():
    loader = DocumentLoader()
    # Plain text without %PDF- magic bytes
    invalid_bytes = b"Hello, this is just plain text, not a PDF."
    with pytest.raises(DocumentValidationError) as exc:
        loader.validate_file("document.pdf", invalid_bytes)
    assert "missing standard '%PDF-'" in str(exc.value)


def test_invalid_extension_rejected(client):
    fake_file = {"file": ("malicious.exe", io.BytesIO(b"%PDF-1.4 exe"), "application/octet-stream")}
    resp = client.post("/documents/upload", files=fake_file)
    assert resp.status_code == 400
    assert "Unsupported file extension" in resp.json()["detail"]


def test_malformed_query_request(client):
    # Empty question / missing required field
    resp = client.post("/query", json={"question": ""})
    assert resp.status_code == 422


def test_embedding_failure_marks_document_failed():
    state_store = get_state_store()
    storage = get_storage_client()

    doc_id = "doc-fail-embed"
    s3_key = f"documents/{doc_id}/test.pdf"
    storage.upload_file(b"%PDF-1.4\n1 0 obj<<>>endobj\n", s3_key)
    state_store.create_document(DocumentState(document_id=doc_id, filename="test.pdf", s3_key=s3_key))

    # Mock failing embedding provider
    mock_embed = MagicMock()
    mock_embed.embed_documents.side_effect = RuntimeError("Bedrock embedding service quota exceeded")

    pipeline = IngestionPipeline(
        storage_client=storage,
        state_store=state_store,
        embedding_provider=mock_embed,
    )

    with pytest.raises(RuntimeError):
        pipeline.process_document(doc_id)

    # State must be safely transitioned to FAILED with error message logged
    doc = state_store.get_document(doc_id)
    assert doc.status == DocumentStatus.FAILED
    assert "quota exceeded" in doc.error_message


def test_vector_store_failure_marks_document_failed():
    state_store = get_state_store()
    storage = get_storage_client()

    doc_id = "doc-fail-vector"
    s3_key = f"documents/{doc_id}/test.pdf"
    storage.upload_file(b"%PDF-1.4\n1 0 obj<<>>endobj\n", s3_key)
    state_store.create_document(DocumentState(document_id=doc_id, filename="test.pdf", s3_key=s3_key))

    # Mock failing vector store
    mock_vec = MagicMock()
    mock_vec.delete_by_document.return_value = 0
    mock_vec.upsert_chunks.side_effect = ConnectionError("Pinecone connection timed out")

    pipeline = IngestionPipeline(
        storage_client=storage,
        state_store=state_store,
        vector_store=mock_vec,
    )

    with pytest.raises(ConnectionError):
        pipeline.process_document(doc_id)

    doc = state_store.get_document(doc_id)
    assert doc.status == DocumentStatus.FAILED
    assert "Pinecone connection timed out" in doc.error_message


def test_graph_store_failure_marks_document_failed():
    state_store = get_state_store()
    storage = get_storage_client()

    doc_id = "doc-fail-graph"
    s3_key = f"documents/{doc_id}/test.pdf"
    storage.upload_file(b"%PDF-1.4\n1 0 obj<<>>endobj\n", s3_key)
    state_store.create_document(DocumentState(document_id=doc_id, filename="test.pdf", s3_key=s3_key))

    # Mock failing graph store
    mock_graph = MagicMock()
    mock_graph.delete_document_graph.return_value = True
    mock_graph.index_document_graph.side_effect = RuntimeError("Neo4j database cluster unreachable")

    pipeline = IngestionPipeline(
        storage_client=storage,
        state_store=state_store,
        graph_store=mock_graph,
    )

    with pytest.raises(RuntimeError):
        pipeline.process_document(doc_id)

    doc = state_store.get_document(doc_id)
    assert doc.status == DocumentStatus.FAILED
    assert "Neo4j database cluster unreachable" in doc.error_message


def test_bedrock_llm_failure_returns_502(client):
    from app.api import dependencies
    from app.main import app

    mock_failing_llm = MagicMock()
    mock_failing_llm.generate.side_effect = Exception("AWS Bedrock model rate limit throttled")

    app.dependency_overrides[dependencies.provide_llm] = lambda: mock_failing_llm
    try:
        resp = client.post("/query", json={"question": "What is the liability cap?"})
        assert resp.status_code == 502
        assert "LLM generation failed" in resp.json()["detail"]
    finally:
        app.dependency_overrides.pop(dependencies.provide_llm, None)
