"""Integration tests for FastAPI REST endpoints."""

import io
from app.models import DocumentStatus
from scripts.generate_sample_pdfs import create_minimal_pdf


def test_health_and_readiness_endpoints(client):
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "healthy"

    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["all_ready"] is True

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    assert "total_documents" in r_metrics.json()


def test_document_upload_query_and_delete_lifecycle(client):
    # 1. Upload valid PDF
    pdf_bytes = create_minimal_pdf(["Page 1: The termination notice requires 30 days written notice."])
    file_payload = {"file": ("test_doc.pdf", io.BytesIO(pdf_bytes), "application/pdf")}

    r_upload = client.post("/documents/upload", files=file_payload)
    assert r_upload.status_code == 202
    data = r_upload.json()
    doc_id = data["document_id"]
    assert data["status"] == "QUEUED"

    # 2. Check document state
    r_status = client.get(f"/documents/{doc_id}")
    assert r_status.status_code == 200
    assert r_status.json()["document_id"] == doc_id

    # 3. Query documents
    query_payload = {
        "question": "What is the termination notice period?",
        "top_k": 3,
    }
    r_query = client.post("/query", json=query_payload)
    assert r_query.status_code == 200
    q_data = r_query.json()
    assert "answer" in q_data
    assert "citations" in q_data
    assert "retrieved_chunks" in q_data

    # 4. Delete document
    r_delete = client.delete(f"/documents/{doc_id}")
    assert r_delete.status_code == 200
    assert r_delete.json()["deleted"] is True

    # 5. Verify deleted from state store
    r_status_after = client.get(f"/documents/{doc_id}")
    assert r_status_after.status_code == 404
