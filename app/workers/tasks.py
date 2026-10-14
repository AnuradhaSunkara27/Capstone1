"""Queue abstraction supporting AWS SQS and thread-safe Local Queue with DLQ."""

import json
import logging
import threading
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class QueueMessage:
    message_id: str
    document_id: str
    receipt_handle: str
    receive_count: int = 1
    body: Dict[str, Any] = None  # type: ignore


class BaseQueue(ABC):
    """Abstract interface for distributed message queues."""

    @abstractmethod
    def send_message(self, document_id: str, extra: Optional[Dict[str, Any]] = None) -> str:
        """Sends a document ingestion task to the queue."""
        pass

    @abstractmethod
    def receive_messages(self, max_messages: int = 5, visibility_timeout: int = 60) -> List[QueueMessage]:
        """Polls for available task messages with visibility lock."""
        pass

    @abstractmethod
    def delete_message(self, receipt_handle: str) -> bool:
        """Acknowledges and removes a successfully processed task message."""
        pass

    @abstractmethod
    def send_to_dlq(self, message: QueueMessage, error_reason: str) -> bool:
        """Moves a poison pill or repeatedly failing message to Dead-Letter Queue."""
        pass


class LocalQueue(BaseQueue):
    """Thread-safe local queue supporting visibility timeouts and Dead-Letter Queue."""

    _instance = None
    _singleton_lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        with cls._singleton_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._lock = threading.RLock()
        # Active available messages: list of dicts
        self._queue: List[Dict[str, Any]] = []
        # In-flight messages: receipt_handle -> { msg, visible_after }
        self._in_flight: Dict[str, Dict[str, Any]] = {}
        # Dead-letter queue
        self._dlq: List[Dict[str, Any]] = []
        self._initialized = True
        logger.info("Initialized LocalQueue singleton with in-memory visibility lock & DLQ")

    def send_message(self, document_id: str, extra: Optional[Dict[str, Any]] = None) -> str:
        with self._lock:
            msg_id = str(uuid.uuid4())
            item = {
                "message_id": msg_id,
                "document_id": document_id,
                "receive_count": 0,
                "body": extra or {},
                "created_at": time.time(),
            }
            self._queue.append(item)
            logger.debug(f"LocalQueue: Enqueued document_id={document_id} (msg_id={msg_id})")
            return msg_id

    def receive_messages(self, max_messages: int = 5, visibility_timeout: int = 60) -> List[QueueMessage]:
        with self._lock:
            now = time.time()
            # 1. Re-queue expired in-flight messages
            expired_receipts = [
                r for r, d in self._in_flight.items() if d["visible_after"] <= now
            ]
            for r in expired_receipts:
                d = self._in_flight.pop(r)
                self._queue.append(d["item"])
                logger.warning(f"Visibility timeout expired for message {d['item']['message_id']}; returned to queue.")

            # 2. Dequeue up to max_messages
            messages: List[QueueMessage] = []
            while self._queue and len(messages) < max_messages:
                item = self._queue.pop(0)
                item["receive_count"] += 1
                receipt_handle = str(uuid.uuid4())
                self._in_flight[receipt_handle] = {
                    "item": item,
                    "visible_after": now + visibility_timeout,
                }
                messages.append(
                    QueueMessage(
                        message_id=item["message_id"],
                        document_id=item["document_id"],
                        receipt_handle=receipt_handle,
                        receive_count=item["receive_count"],
                        body=item["body"],
                    )
                )

            return messages

    def delete_message(self, receipt_handle: str) -> bool:
        with self._lock:
            if receipt_handle in self._in_flight:
                del self._in_flight[receipt_handle]
                return True
            return False

    def send_to_dlq(self, message: QueueMessage, error_reason: str) -> bool:
        with self._lock:
            self.delete_message(message.receipt_handle)
            dlq_record = {
                "message_id": message.message_id,
                "document_id": message.document_id,
                "receive_count": message.receive_count,
                "error_reason": error_reason,
                "dead_lettered_at": time.time(),
            }
            self._dlq.append(dlq_record)
            logger.error(
                f"Moved message {message.message_id} (document {message.document_id}) to DLQ: {error_reason}"
            )
            return True


class SQSQueue(BaseQueue):
    """Production AWS SQS implementation with dead-letter queue routing."""

    def __init__(self, queue_url: Optional[str] = None, dlq_url: Optional[str] = None):
        import boto3
        from botocore.config import Config

        self.queue_url = queue_url or settings.SQS_QUEUE_URL
        self.dlq_url = dlq_url or settings.SQS_DLQ_URL

        session_kwargs = {"region_name": settings.AWS_REGION}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            session_kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            session_kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

        config = Config(retries={"max_attempts": 3, "mode": "standard"})
        client_kwargs = {"config": config}
        if settings.AWS_ENDPOINT_URL:
            client_kwargs["endpoint_url"] = settings.AWS_ENDPOINT_URL

        self.sqs = boto3.client("sqs", **session_kwargs, **client_kwargs)
        logger.info(f"Initialized AWS SQSQueue at {self.queue_url}")

    def send_message(self, document_id: str, extra: Optional[Dict[str, Any]] = None) -> str:
        body = {"document_id": document_id, "extra": extra or {}}
        resp = self.sqs.send_message(
            QueueUrl=self.queue_url,
            MessageBody=json.dumps(body),
        )
        return resp["MessageId"]

    def receive_messages(self, max_messages: int = 5, visibility_timeout: int = 60) -> List[QueueMessage]:
        resp = self.sqs.receive_message(
            QueueUrl=self.queue_url,
            MaxNumberOfMessages=min(max_messages, 10),
            VisibilityTimeout=visibility_timeout,
            WaitTimeSeconds=5,
            AttributeNames=["ApproximateReceiveCount"],
        )
        items = resp.get("Messages", [])
        messages: List[QueueMessage] = []
        for m in items:
            body = json.loads(m["Body"])
            rec_count = int(m.get("Attributes", {}).get("ApproximateReceiveCount", 1))
            messages.append(
                QueueMessage(
                    message_id=m["MessageId"],
                    document_id=body.get("document_id", ""),
                    receipt_handle=m["ReceiptHandle"],
                    receive_count=rec_count,
                    body=body.get("extra", {}),
                )
            )
        return messages

    def delete_message(self, receipt_handle: str) -> bool:
        self.sqs.delete_message(QueueUrl=self.queue_url, ReceiptHandle=receipt_handle)
        return True

    def send_to_dlq(self, message: QueueMessage, error_reason: str) -> bool:
        if self.dlq_url:
            body = {
                "message_id": message.message_id,
                "document_id": message.document_id,
                "receive_count": message.receive_count,
                "error_reason": error_reason,
            }
            self.sqs.send_message(QueueUrl=self.dlq_url, MessageBody=json.dumps(body))
        self.delete_message(message.receipt_handle)
        return True


def get_queue() -> BaseQueue:
    """Factory creating queue based on configuration."""
    if settings.USE_LOCAL_QUEUE:
        return LocalQueue()
    return SQSQueue()
