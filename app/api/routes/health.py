"""Health, readiness, and metrics endpoints for ECS and Kubernetes probes."""

from fastapi import APIRouter
from app.api.dependencies import GraphStoreDep, StateStoreDep, StorageDep, VectorStoreDep
from app.models import DocumentStatus, HealthCheckResponse, MetricResponse, ReadyCheckResponse

router = APIRouter(tags=["Health & Monitoring"])


@router.get("/health", response_model=HealthCheckResponse, summary="Liveness Probe")
def liveness_check():
    """Returns basic liveness state for container orchestrator health checks."""
    return HealthCheckResponse()


@router.get("/ready", response_model=ReadyCheckResponse, summary="Readiness Probe")
def readiness_check(
    storage: StorageDep,
    state_store: StateStoreDep,
    vector_store: VectorStoreDep,
    graph_store: GraphStoreDep,
):
    """Verifies end-to-end connectivity across storage, state, vector, and graph layers."""
    storage_ok = storage.health_check()
    state_ok = state_store.health_check()
    vector_ok = vector_store.health_check()
    graph_ok = graph_store.health_check()

    all_ready = bool(storage_ok and state_ok and vector_ok and graph_ok)
    return ReadyCheckResponse(
        status="ready" if all_ready else "degraded",
        storage_status="healthy" if storage_ok else "unhealthy",
        state_store_status="healthy" if state_ok else "unhealthy",
        vector_store_status="healthy" if vector_ok else "unhealthy",
        graph_store_status="healthy" if graph_ok else "unhealthy",
        all_ready=all_ready,
    )


@router.get("/metrics", response_model=MetricResponse, summary="System Metrics")
def system_metrics(state_store: StateStoreDep, vector_store: VectorStoreDep):
    """Provides key operational counts and document state distribution."""
    docs = state_store.list_documents(limit=1000)
    all_chunks = vector_store.get_all_chunks()

    counts = {s: 0 for s in DocumentStatus}
    for d in docs:
        counts[d.status] = counts.get(d.status, 0) + 1

    return MetricResponse(
        total_documents=len(docs),
        queued_documents=counts.get(DocumentStatus.QUEUED, 0),
        processing_documents=counts.get(DocumentStatus.PROCESSING, 0),
        completed_documents=counts.get(DocumentStatus.DONE, 0),
        failed_documents=counts.get(DocumentStatus.FAILED, 0),
        total_indexed_chunks=len(all_chunks),
        total_graph_nodes=len(all_chunks) * 2,
    )
