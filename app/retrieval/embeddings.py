"""Embeddings abstraction supporting Amazon Bedrock Titan and local deterministic mock."""

import hashlib
import json
import logging
import math
from abc import ABC, abstractmethod
from typing import List, Optional

from app.config import settings

logger = logging.getLogger(__name__)


class BaseEmbeddings(ABC):
    """Abstract base class for generating dense vector embeddings."""

    @abstractmethod
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """Generates embeddings for a batch of text documents."""
        pass

    @abstractmethod
    def embed_query(self, text: str) -> List[float]:
        """Generates embedding for a single search query."""
        pass


class MockEmbeddings(BaseEmbeddings):
    """Deterministic local mock embedding generator.

    Produces normalized, reproducible 1536-dimensional vectors using token hashing
    and seeded projection. Texts sharing key terms yield predictably higher cosine similarity,
    allowing vector retrieval logic, reranking, and tests to run offline accurately.
    """

    def __init__(self, dimension: int = 1536):
        self.dimension = dimension

    def _embed_single(self, text: str) -> List[float]:
        tokens = [t.lower() for t in text.split() if t.isalnum() or len(t) > 2]
        if not tokens:
            tokens = ["empty"]

        vec = [0.0] * self.dimension

        for token in tokens:
            # Hash token to multiple indices with alternating signs
            h = int(hashlib.sha256(token.encode("utf-8")).hexdigest(), 16)
            for i in range(8):
                idx = (h + i * 193) % self.dimension
                sign = 1.0 if ((h >> i) & 1) else -1.0
                vec[idx] += sign * (1.0 + (len(token) / 10.0))

        # L2 Normalize vector
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0.0:
            vec = [x / norm for x in vec]
        else:
            vec[0] = 1.0

        return vec

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_single(t) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        return self._embed_single(text)


class BedrockEmbeddings(BaseEmbeddings):
    """Production embeddings provider via Amazon Bedrock Runtime."""

    def __init__(
        self,
        model_id: Optional[str] = None,
        region_name: Optional[str] = None,
        dimension: int = 1536,
    ):
        import boto3
        from botocore.config import Config

        self.model_id = model_id or settings.BEDROCK_EMBEDDING_MODEL
        self.region_name = region_name or settings.AWS_REGION
        self.dimension = dimension

        session_kwargs = {"region_name": self.region_name}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            session_kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            session_kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

        config = Config(retries={"max_attempts": 3, "mode": "standard"})
        client_kwargs = {"config": config}
        if settings.AWS_ENDPOINT_URL:
            client_kwargs["endpoint_url"] = settings.AWS_ENDPOINT_URL

        self.client = boto3.client("bedrock-runtime", **session_kwargs, **client_kwargs)
        logger.info(f"Initialized BedrockEmbeddings with model: {self.model_id}")

    def embed_query(self, text: str) -> List[float]:
        body = json.dumps({"inputText": text, "dimensions": self.dimension, "normalize": True})
        response = self.client.invoke_model(
            modelId=self.model_id,
            contentType="application/json",
            accept="application/json",
            body=body,
        )
        response_body = json.loads(response["body"].read())
        return response_body["embedding"]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        # Bedrock Titan v2 takes single input per call or batch
        embeddings: List[List[float]] = []
        for text in texts:
            embeddings.append(self.embed_query(text))
        return embeddings


def get_embedding_provider() -> BaseEmbeddings:
    """Factory returning configured embedding provider."""
    if settings.USE_MOCK_EMBEDDINGS:
        return MockEmbeddings(dimension=settings.EMBEDDING_DIMENSION)
    return BedrockEmbeddings(
        model_id=settings.BEDROCK_EMBEDDING_MODEL,
        region_name=settings.AWS_REGION,
        dimension=settings.EMBEDDING_DIMENSION,
    )
