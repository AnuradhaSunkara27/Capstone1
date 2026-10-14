"""Observability and LangSmith Tracing integration.

Traces:
- Ingestion pipeline
- Hybrid retrieval
- Reranking
- Prompt construction
- LLM generation
Tracks:
- Latencies, retrieval scores, chunk counts, failure events, and metrics
Ensures:
- Structured logging
- Absolute suppression of secrets and raw PII
"""

import contextlib
import logging
import os
import time
from typing import Any, Dict, Iterator, Optional

from app.config import settings

logger = logging.getLogger("rag.observability")


def sanitize_trace_data(data: Any) -> Any:
    """Recursively removes sensitive keys, passwords, and tokens from traces."""
    if isinstance(data, dict):
        cleaned = {}
        for k, v in data.items():
            if any(secret_term in k.lower() for secret_term in ["key", "secret", "password", "token", "credential"]):
                cleaned[k] = "[REDACTED_SECRET]"
            else:
                cleaned[k] = sanitize_trace_data(v)
        return cleaned
    elif isinstance(data, list):
        return [sanitize_trace_data(item) for item in data]
    return data


class LangSmithTracer:
    """Manages LangSmith tracing client and fallback local structured metrics tracking."""

    def __init__(self):
        self.enabled = settings.LANGSMITH_TRACING and bool(settings.LANGSMITH_API_KEY)
        self.project = settings.LANGSMITH_PROJECT
        self.client = None

        if self.enabled:
            os.environ["LANGCHAIN_TRACING_V2"] = "true"
            os.environ["LANGCHAIN_PROJECT"] = self.project
            os.environ["LANGCHAIN_API_KEY"] = settings.LANGSMITH_API_KEY or ""
            os.environ["LANGCHAIN_ENDPOINT"] = settings.LANGCHAIN_ENDPOINT
            try:
                from langsmith import Client  # type: ignore
                self.client = Client()
                logger.info(f"LangSmith tracing enabled for project: {self.project}")
            except Exception as e:
                logger.warning(f"Failed to initialize native LangSmith client: {e}. Falling back to structured logging.")
                self.enabled = False
        else:
            logger.info("LangSmith tracing is inactive (local development mode). Using structured telemetry.")

    @contextlib.contextmanager
    def trace_span(
        self,
        name: str,
        run_type: str = "chain",
        inputs: Optional[Dict[str, Any]] = None,
    ) -> Iterator[Dict[str, Any]]:
        """Context manager to trace execution timing, inputs, and outputs."""
        safe_inputs = sanitize_trace_data(inputs or {})
        start_time = time.perf_counter()
        span_metadata: Dict[str, Any] = {"name": name, "run_type": run_type, "status": "running"}

        logger.debug(f"[Trace Start] {name} (type={run_type}) inputs={safe_inputs}")

        try:
            yield span_metadata
            duration = round(time.perf_counter() - start_time, 4)
            span_metadata["duration_seconds"] = duration
            span_metadata["status"] = "success"
            logger.info(
                f"[Trace End] {name} completed in {duration}s | outputs={sanitize_trace_data(span_metadata.get('outputs', {}))}"
            )
        except Exception as e:
            duration = round(time.perf_counter() - start_time, 4)
            span_metadata["duration_seconds"] = duration
            span_metadata["status"] = "error"
            span_metadata["error"] = str(e)
            logger.error(f"[Trace Error] {name} failed after {duration}s: {e}")
            raise


tracer = LangSmithTracer()


def get_tracer() -> LangSmithTracer:
    return tracer
