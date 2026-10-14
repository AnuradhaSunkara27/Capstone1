"""Distributed Ingestion Worker.

Scalable, stateless background worker compatible with AWS ECS Fargate.
Features:
- Idempotent document ingestion
- Exponential backoff retry handling
- Automatic Dead-Letter Queue (DLQ) routing for poison pills
- Graceful SIGINT/SIGTERM shutdown
- Structured logging
"""

import argparse
import logging
import os
import signal
import sys
import time
from typing import Optional

from app.config import settings
from app.ingestion.pipeline import IngestionPipeline, get_ingestion_pipeline
from app.models import DocumentStatus
from app.storage.dynamodb import BaseStateStore, get_state_store
from app.workers.tasks import BaseQueue, QueueMessage, get_queue

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='{"time":"%(asctime)s", "level":"%(levelname)s", "worker_pid": %(process)d, "module":"%(name)s", "message":"%(message)s"}',
)
logger = logging.getLogger("worker.ingestion")


class IngestionWorker:
    """Stateless worker loop for consuming and processing document ingestion tasks."""

    def __init__(
        self,
        queue: Optional[BaseQueue] = None,
        pipeline: Optional[IngestionPipeline] = None,
        state_store: Optional[BaseStateStore] = None,
        max_retries: Optional[int] = None,
        poll_interval: Optional[float] = None,
    ):
        self.queue = queue or get_queue()
        self.pipeline = pipeline or get_ingestion_pipeline()
        self.state_store = state_store or get_state_store()
        self.max_retries = max_retries or settings.WORKER_MAX_RETRIES
        self.poll_interval = poll_interval or settings.WORKER_POLL_INTERVAL_SECONDS
        self._running = True

        # Signal handlers for graceful shutdown on ECS Fargate task stopping
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

    def _handle_shutdown(self, signum, frame):
        logger.info(f"Shutdown signal ({signum}) received. Draining in-flight tasks and exiting...")
        self._running = False

    def process_single_message(self, msg: QueueMessage) -> bool:
        """Processes a single task message with idempotency and retry backoff."""
        doc_id = msg.document_id
        logger.info(f"Worker picked up task for document_id={doc_id} (attempt={msg.receive_count})")

        # 1. Inspect state
        doc_state = self.state_store.get_document(doc_id)
        if not doc_state:
            logger.error(f"Document {doc_id} not found in state store. Sending to DLQ.")
            self.queue.send_to_dlq(msg, error_reason="Document record not found in state store")
            return False

        # 2. Idempotency: if already DONE, acknowledge and remove message immediately
        if doc_state.status == DocumentStatus.DONE:
            logger.info(f"Document {doc_id} already successfully processed. Acknowledging message.")
            self.queue.delete_message(msg.receipt_handle)
            return True

        # 3. Check retry threshold
        if msg.receive_count > self.max_retries:
            err_msg = f"Exceeded max retries ({self.max_retries}) for document {doc_id}"
            logger.error(err_msg)
            self.state_store.update_status(
                document_id=doc_id,
                from_status=None,
                to_status=DocumentStatus.FAILED,
                error_message=err_msg,
            )
            self.queue.send_to_dlq(msg, error_reason=err_msg)
            return False

        # 4. Execute ingestion pipeline
        try:
            self.pipeline.process_document(doc_id)
            # Acknowledge message upon success
            self.queue.delete_message(msg.receipt_handle)
            logger.info(f"Task completed successfully for document_id={doc_id}")
            return True
        except Exception as e:
            logger.exception(f"Pipeline error for document_id={doc_id}: {e}")
            # Calculate exponential backoff sleep (e.g. 2, 4, 8 seconds)
            backoff_seconds = min(30, 2 ** msg.receive_count)
            logger.info(f"Applying backoff delay of {backoff_seconds}s before next attempt for {doc_id}")
            time.sleep(backoff_seconds)
            # Do NOT delete message - let visibility timeout expire or increment retry count
            return False

    def run(self, once: bool = False):
        """Continuous polling loop."""
        logger.info(f"Worker started with poll_interval={self.poll_interval}s, max_retries={self.max_retries}")

        while self._running:
            try:
                messages = self.queue.receive_messages(
                    max_messages=5,
                    visibility_timeout=settings.WORKER_VISIBILITY_TIMEOUT,
                )

                if not messages:
                    if once:
                        logger.info("No messages in queue and once=True; exiting worker.")
                        break
                    time.sleep(self.poll_interval)
                    continue

                for msg in messages:
                    if not self._running:
                        break
                    self.process_single_message(msg)

                if once:
                    break

            except Exception as e:
                logger.error(f"Worker iteration error: {e}")
                time.sleep(self.poll_interval)

        logger.info("Worker stopped cleanly.")


def main():
    parser = argparse.ArgumentParser(description="Distributed Ingestion Worker")
    parser.add_argument("--once", action="store_true", help="Process current queue items and exit")
    args = parser.parse_args()

    worker = IngestionWorker()
    worker.run(once=args.once)


if __name__ == "__main__":
    main()
