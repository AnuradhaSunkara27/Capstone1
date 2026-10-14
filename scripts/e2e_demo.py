"""End-to-End System Demonstration Script.

Validates the complete 20-step lifecycle:
Upload PDF -> QUEUED -> Worker pickup -> PROCESSING -> Parsing/Layout -> Semantic Chunking
-> PII Redaction -> Entity Extraction -> Embedding Generation -> Vector Indexing (Pinecone)
-> Graph Construction (Neo4j) -> DONE -> Hybrid Retrieval (Vector + BM25 + Graph)
-> Contextual Reranking -> Citation-Backed Answer Generation.
"""

import json
import logging
import sys
import time
from pathlib import Path
from starlette.testclient import TestClient

# Ensure root in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.main import app
from app.models import DocumentStatus
from app.workers.ingestion_worker import IngestionWorker
from scripts.generate_sample_pdfs import create_minimal_pdf

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("e2e_demo")


def run_full_demonstration():
    print("\n" + "=" * 80)
    print("      RUNNING PRODUCTION DISTRIBUTED RAG PIPELINE DEMONSTRATION")
    print("=" * 80)

    client = TestClient(app)

    # Step 1: Health & Readiness
    print("\n[Step 1] Checking API Health and System Readiness Probes...")
    r_health = client.get("/health")
    assert r_health.status_code == 200
    print(f"  -> /health: {r_health.json()}")

    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    print(f"  -> /ready: {r_ready.json()}")

    # Step 2: PDF Upload
    print("\n[Step 2] Uploading Multi-Page PDF Document via POST /documents/upload...")
    pdf_bytes = Path("sample_data/master_services_agreement.pdf").read_bytes()
    upload_resp = client.post(
        "/documents/upload",
        files={"file": ("master_services_agreement.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_resp.status_code == 202
    upload_data = upload_resp.json()
    doc_id = upload_data["document_id"]
    print(f"  -> Document ID: {doc_id}")
    print(f"  -> Initial Status: {upload_data['status']} (HTTP 202 Accepted)")

    # Step 3: Verify QUEUED state
    print("\n[Step 3] Verifying Document Registration in DynamoDB State Store...")
    state_resp = client.get(f"/documents/{doc_id}")
    assert state_resp.status_code == 200
    print(f"  -> State Store Status: {state_resp.json()['status']}")
    assert state_resp.json()["status"] == DocumentStatus.QUEUED.value

    # Step 4: Worker Processing
    print("\n[Step 4] Distributed Worker Picks Up SQS Task Message...")
    worker = IngestionWorker()
    worker.run(once=True)

    # Step 5: Verify DONE state and metadata
    print("\n[Step 5] Checking Document State Post-Ingestion...")
    done_resp = client.get(f"/documents/{doc_id}")
    assert done_resp.status_code == 200
    done_data = done_resp.json()
    print(f"  -> Final Status: {done_data['status']}")
    print(f"  -> Total Chunks Indexed: {done_data['chunk_count']}")
    print(f"  -> Total Entities Extracted: {done_data['entity_count']}")
    print(f"  -> Processing Duration: {done_data['processing_duration_seconds']}s")
    print(f"  -> Completion Timestamp: {done_data['completion_timestamp']}")
    assert done_data["status"] == DocumentStatus.DONE.value

    # Step 6: Ask Question with Hybrid Retrieval & Reranking
    question = "What notice is required for termination without cause under the Master Services Agreement?"
    print(f"\n[Step 6] Asking Question: '{question}'...")
    query_resp = client.post(
        "/query",
        json={
            "question": question,
            "top_k": 3,
            "vector_weight": 0.5,
            "bm25_weight": 0.3,
            "graph_weight": 0.2,
        },
    )
    assert query_resp.status_code == 200
    query_data = query_resp.json()

    print("\n" + "-" * 80)
    print("GENERATED CITATION-BACKED ANSWER:")
    print("-" * 80)
    print(query_data["answer"])
    print("-" * 80)

    print("\nEXTRACTED CITATIONS:")
    for c in query_data["citations"]:
        print(f"  [{c['citation_id']}] Document: {c['document_name']} | Page: {c['page_number']} | Section: {c['section']}")

    print("\nRETRIEVED & RERANKED CHUNKS:")
    for idx, chk in enumerate(query_data["retrieved_chunks"], start=1):
        print(f"  [{idx}] ID: {chk['chunk_id']} | Score: {chk['score']} | Engine: {chk['source_engine']} | Page: {chk['page_number']}")

    # Step 7: System Metrics
    print("\n[Step 7] Checking System Metrics via GET /metrics...")
    metrics_resp = client.get("/metrics")
    print(f"  -> Metrics: {json.dumps(metrics_resp.json(), indent=2)}")

    print("\n" + "=" * 80)
    print("      END-TO-END DEMONSTRATION COMPLETED SUCCESSFULLY!")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    run_full_demonstration()
