"""DynamoDB State Machine and Document Life Cycle Management.

Provides atomic state transitions, idempotency guards, and tracking for:
QUEUED -> PROCESSING -> DONE / FAILED, RETRYING, DELETING.
Includes AWS DynamoDB implementation and thread-safe Local State Store fallback.
"""

import json
import logging
import os
import threading
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import settings
from app.models import DocumentState, DocumentStatus

logger = logging.getLogger(__name__)


class StateTransitionError(Exception):
    """Raised when an invalid or unpermitted state transition is attempted."""
    pass


class DocumentNotFoundError(Exception):
    """Raised when a document state record does not exist."""
    pass


class BaseStateStore(ABC):
    """Abstract interface for managing document ingestion state."""

    @abstractmethod
    def create_document(self, doc: DocumentState) -> DocumentState:
        """Atomically registers a new document in QUEUED state."""
        pass

    @abstractmethod
    def get_document(self, document_id: str) -> Optional[DocumentState]:
        """Retrieves current document state by document_id."""
        pass

    @abstractmethod
    def update_status(
        self,
        document_id: str,
        from_status: Optional[DocumentStatus],
        to_status: DocumentStatus,
        error_message: Optional[str] = None,
        chunk_count: Optional[int] = None,
        entity_count: Optional[int] = None,
        duration_seconds: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DocumentState:
        """Atomically transitions status with condition checks."""
        pass

    @abstractmethod
    def increment_retry(self, document_id: str) -> DocumentState:
        """Increments retry counter and sets status to RETRYING."""
        pass

    @abstractmethod
    def list_documents(self, status: Optional[DocumentStatus] = None, limit: int = 50) -> List[DocumentState]:
        """Lists documents, optionally filtered by status."""
        pass

    @abstractmethod
    def delete_document(self, document_id: str) -> bool:
        """Removes the document state record."""
        pass

    @abstractmethod
    def health_check(self) -> bool:
        """Validates state store health."""
        pass


class LocalDynamoDBStore(BaseStateStore):
    """Thread-safe and persistent local state store using a JSON file."""

    def __init__(self, state_file: Optional[str] = None):
        self.state_file = Path(state_file or settings.LOCAL_STATE_FILE).resolve()
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._records: Dict[str, Dict[str, Any]] = {}
        self._load()
        logger.info(f"Initialized LocalDynamoDBStore at {self.state_file}")

    def _load(self):
        with self._lock:
            if self.state_file.exists():
                try:
                    with open(self.state_file, "r", encoding="utf-8") as f:
                        self._records = json.load(f)
                except Exception as e:
                    logger.warning(f"Failed to read local state file, starting empty: {e}")
                    self._records = {}
            else:
                self._records = {}

    def _persist(self):
        # Atomic file write
        temp_file = self.state_file.with_suffix(f"{self.state_file.suffix}.tmp")
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(self._records, f, indent=2)
        temp_file.replace(self.state_file)

    def create_document(self, doc: DocumentState) -> DocumentState:
        with self._lock:
            self._load()
            if doc.document_id in self._records:
                existing = self._records[doc.document_id]
                # Idempotency check: if already completed or processing, do not overwrite blindly
                if existing.get("status") in [DocumentStatus.DONE.value, DocumentStatus.PROCESSING.value]:
                    logger.info(f"Document {doc.document_id} already exists with status {existing.get('status')}")
                    return DocumentState(**existing)
            self._records[doc.document_id] = doc.model_dump()
            self._persist()
            return doc

    def get_document(self, document_id: str) -> Optional[DocumentState]:
        with self._lock:
            if document_id not in self._records:
                self._load()
            data = self._records.get(document_id)
            if not data:
                return None
            return DocumentState(**data)

    def update_status(
        self,
        document_id: str,
        from_status: Optional[DocumentStatus],
        to_status: DocumentStatus,
        error_message: Optional[str] = None,
        chunk_count: Optional[int] = None,
        entity_count: Optional[int] = None,
        duration_seconds: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DocumentState:
        with self._lock:
            if document_id not in self._records:
                raise DocumentNotFoundError(f"Document {document_id} not found in state store.")

            current = self._records[document_id]
            current_status = DocumentStatus(current["status"])

            # Enforce optimistic locking / state transition rules
            if from_status is not None and current_status != from_status:
                raise StateTransitionError(
                    f"Conditional check failed for {document_id}: expected {from_status}, but was {current_status}"
                )

            current["status"] = to_status.value
            current["updated_timestamp"] = datetime.now(timezone.utc).isoformat()
            if error_message is not None:
                current["error_message"] = error_message
            if chunk_count is not None:
                current["chunk_count"] = chunk_count
            if entity_count is not None:
                current["entity_count"] = entity_count
            if duration_seconds is not None:
                current["processing_duration_seconds"] = duration_seconds
            if metadata:
                current.setdefault("metadata", {}).update(metadata)
            if to_status == DocumentStatus.DONE:
                current["completion_timestamp"] = datetime.now(timezone.utc).isoformat()

            self._records[document_id] = current
            self._persist()
            return DocumentState(**current)

    def increment_retry(self, document_id: str) -> DocumentState:
        with self._lock:
            if document_id not in self._records:
                raise DocumentNotFoundError(f"Document {document_id} not found.")
            current = self._records[document_id]
            current["retry_count"] = current.get("retry_count", 0) + 1
            current["status"] = DocumentStatus.RETRYING.value
            current["updated_timestamp"] = datetime.now(timezone.utc).isoformat()
            self._records[document_id] = current
            self._persist()
            return DocumentState(**current)

    def list_documents(self, status: Optional[DocumentStatus] = None, limit: int = 50) -> List[DocumentState]:
        with self._lock:
            results = []
            for item in self._records.values():
                if status is None or item.get("status") == status.value:
                    results.append(DocumentState(**item))
                    if len(results) >= limit:
                        break
            return results

    def delete_document(self, document_id: str) -> bool:
        with self._lock:
            if document_id in self._records:
                del self._records[document_id]
                self._persist()
                return True
            return False

    def health_check(self) -> bool:
        return self.state_file.parent.exists()


class DynamoDBStateStore(BaseStateStore):
    """Production AWS DynamoDB state store with conditional expressions for ACID transitions."""

    def __init__(self, table_name: Optional[str] = None):
        import boto3
        from botocore.config import Config

        self.table_name = table_name or settings.DYNAMODB_TABLE
        session_kwargs = {"region_name": settings.AWS_REGION}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            session_kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            session_kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

        config = Config(retries={"max_attempts": 3, "mode": "standard"})
        client_kwargs = {"config": config}
        if settings.AWS_ENDPOINT_URL:
            client_kwargs["endpoint_url"] = settings.AWS_ENDPOINT_URL

        dynamodb = boto3.resource("dynamodb", **session_kwargs, **client_kwargs)
        self.table = dynamodb.Table(self.table_name)
        logger.info(f"Initialized DynamoDBStateStore for table: {self.table_name}")

    def create_document(self, doc: DocumentState) -> DocumentState:
        from botocore.exceptions import ClientError
        try:
            # Conditional write: only put if document_id does not already exist
            self.table.put_item(
                Item=doc.model_dump(),
                ConditionExpression="attribute_not_exists(document_id)",
            )
            return doc
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                logger.info(f"Document {doc.document_id} already exists in DynamoDB.")
                existing = self.get_document(doc.document_id)
                if existing:
                    return existing
            logger.error(f"Failed to create document {doc.document_id} in DynamoDB: {e}")
            raise

    def get_document(self, document_id: str) -> Optional[DocumentState]:
        resp = self.table.get_item(Key={"document_id": document_id})
        item = resp.get("Item")
        if not item:
            return None
        return DocumentState(**item)

    def update_status(
        self,
        document_id: str,
        from_status: Optional[DocumentStatus],
        to_status: DocumentStatus,
        error_message: Optional[str] = None,
        chunk_count: Optional[int] = None,
        entity_count: Optional[int] = None,
        duration_seconds: Optional[float] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DocumentState:
        from botocore.exceptions import ClientError

        update_expr_parts = ["#st = :to_st", "#up = :up_ts"]
        expr_attr_names = {"#st": "status", "#up": "updated_timestamp"}
        expr_attr_values = {
            ":to_st": to_status.value,
            ":up_ts": datetime.now(timezone.utc).isoformat(),
        }

        if error_message is not None:
            update_expr_parts.append("#err = :err")
            expr_attr_names["#err"] = "error_message"
            expr_attr_values[":err"] = error_message
        if chunk_count is not None:
            update_expr_parts.append("#cc = :cc")
            expr_attr_names["#cc"] = "chunk_count"
            expr_attr_values[":cc"] = chunk_count
        if entity_count is not None:
            update_expr_parts.append("#ec = :ec")
            expr_attr_names["#ec"] = "entity_count"
            expr_attr_values[":ec"] = entity_count
        if duration_seconds is not None:
            update_expr_parts.append("#dur = :dur")
            expr_attr_names["#dur"] = "processing_duration_seconds"
            expr_attr_values[":dur"] = str(duration_seconds)
        if to_status == DocumentStatus.DONE:
            update_expr_parts.append("#comp = :comp_ts")
            expr_attr_names["#comp"] = "completion_timestamp"
            expr_attr_values[":comp_ts"] = datetime.now(timezone.utc).isoformat()

        condition_expr = "attribute_exists(document_id)"
        if from_status is not None:
            condition_expr += " AND #st = :from_st"
            expr_attr_values[":from_st"] = from_status.value

        try:
            resp = self.table.update_item(
                Key={"document_id": document_id},
                UpdateExpression="SET " + ", ".join(update_expr_parts),
                ConditionExpression=condition_expr,
                ExpressionAttributeNames=expr_attr_names,
                ExpressionAttributeValues=expr_attr_values,
                ReturnValues="ALL_NEW",
            )
            return DocumentState(**resp["Attributes"])
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise StateTransitionError(f"DynamoDB conditional check failed for {document_id}: status was not {from_status}")
            logger.error(f"Failed to update status for {document_id}: {e}")
            raise

    def increment_retry(self, document_id: str) -> DocumentState:
        resp = self.table.update_item(
            Key={"document_id": document_id},
            UpdateExpression="SET #st = :re_st, retry_count = if_not_exists(retry_count, :zero) + :one, #up = :up_ts",
            ExpressionAttributeNames={"#st": "status", "#up": "updated_timestamp"},
            ExpressionAttributeValues={
                ":re_st": DocumentStatus.RETRYING.value,
                ":zero": 0,
                ":one": 1,
                ":up_ts": datetime.now(timezone.utc).isoformat(),
            },
            ReturnValues="ALL_NEW",
        )
        return DocumentState(**resp["Attributes"])

    def list_documents(self, status: Optional[DocumentStatus] = None, limit: int = 50) -> List[DocumentState]:
        scan_kwargs = {"Limit": limit}
        if status:
            scan_kwargs["FilterExpression"] = "#st = :status"
            scan_kwargs["ExpressionAttributeNames"] = {"#st": "status"}
            scan_kwargs["ExpressionAttributeValues"] = {":status": status.value}

        resp = self.table.scan(**scan_kwargs)
        return [DocumentState(**item) for item in resp.get("Items", [])]

    def delete_document(self, document_id: str) -> bool:
        self.table.delete_item(Key={"document_id": document_id})
        return True

    def health_check(self) -> bool:
        try:
            self.table.load()
            return True
        except Exception as e:
            logger.warning(f"DynamoDB health check failed for table {self.table_name}: {e}")
            return False


_state_store_instance: Optional[BaseStateStore] = None
_state_store_lock = threading.Lock()


def get_state_store() -> BaseStateStore:
    """Factory creating singleton state store based on configuration."""
    global _state_store_instance
    with _state_store_lock:
        if _state_store_instance is None:
            if settings.USE_LOCAL_STATE_STORE:
                _state_store_instance = LocalDynamoDBStore()
            else:
                _state_store_instance = DynamoDBStateStore()
        return _state_store_instance
