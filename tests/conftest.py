"""Pytest configuration and shared test fixtures."""

import os
import shutil
import tempfile
import pytest
from starlette.testclient import TestClient

from app.config import settings
from app.main import app
from app.storage.dynamodb import LocalDynamoDBStore, get_state_store
from app.storage.neo4j import LocalGraphStore, get_graph_store
from app.storage.pinecone import LocalVectorStore, get_vector_store
from app.storage.s3 import LocalStorageClient, get_storage_client
from app.workers.tasks import LocalQueue, get_queue


@pytest.fixture(scope="session", autouse=True)
def test_environment():
    """Configures safe local fallback testing environment."""
    test_dir = tempfile.mkdtemp(prefix="rag_test_")
    settings.LOCAL_STORAGE_DIR = os.path.join(test_dir, "s3")
    settings.LOCAL_STATE_FILE = os.path.join(test_dir, "dynamodb_state.json")
    settings.LOCAL_VECTOR_FILE = os.path.join(test_dir, "vector_store.json")
    settings.LOCAL_GRAPH_FILE = os.path.join(test_dir, "graph_store.json")
    settings.USE_LOCAL_STORAGE = True
    settings.USE_LOCAL_STATE_STORE = True
    settings.USE_LOCAL_VECTOR_STORE = True
    settings.USE_LOCAL_GRAPH_STORE = True
    settings.USE_LOCAL_QUEUE = True
    settings.USE_MOCK_LLM = True
    settings.USE_MOCK_EMBEDDINGS = True

    yield test_dir
    shutil.rmtree(test_dir, ignore_errors=True)


@pytest.fixture
def client():
    """FastAPI TestClient fixture."""
    with TestClient(app) as c:
        yield c


@pytest.fixture
def clean_storage():
    """Provides freshly initialized local storage layers for isolated tests."""
    storage = get_storage_client()
    state_store = get_state_store()
    vector_store = get_vector_store()
    graph_store = get_graph_store()
    queue = get_queue()

    return {
        "storage": storage,
        "state_store": state_store,
        "vector_store": vector_store,
        "graph_store": graph_store,
        "queue": queue,
    }
