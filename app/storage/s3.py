"""Storage client abstraction: AWS S3 with local disk fallback."""

import logging
import os
import shutil
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


class BaseStorageClient(ABC):
    """Abstract interface for raw document binary storage."""

    @abstractmethod
    def upload_file(self, file_bytes: bytes, key: str, content_type: str = "application/pdf") -> str:
        """Uploads document bytes and returns the storage URI or key."""
        pass

    @abstractmethod
    def download_file(self, key: str) -> bytes:
        """Downloads document bytes by key."""
        pass

    @abstractmethod
    def delete_file(self, key: str) -> bool:
        """Deletes document bytes by key."""
        pass

    @abstractmethod
    def file_exists(self, key: str) -> bool:
        """Checks if a file exists."""
        pass

    @abstractmethod
    def health_check(self) -> bool:
        """Validates storage service connectivity."""
        pass


class LocalStorageClient(BaseStorageClient):
    """Local filesystem storage driver for offline development and testing."""

    def __init__(self, base_dir: Optional[str] = None):
        self.base_dir = Path(base_dir or settings.LOCAL_STORAGE_DIR).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Initialized LocalStorageClient at {self.base_dir}")

    def _resolve_path(self, key: str) -> Path:
        # Sanitize path to prevent directory traversal
        sanitized = os.path.normpath(key).lstrip("/\\")
        return self.base_dir / sanitized

    def upload_file(self, file_bytes: bytes, key: str, content_type: str = "application/pdf") -> str:
        target_path = self._resolve_path(key)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic write pattern
        temp_path = target_path.with_suffix(f"{target_path.suffix}.tmp")
        with open(temp_path, "wb") as f:
            f.write(file_bytes)
        temp_path.replace(target_path)
        logger.debug(f"Saved {len(file_bytes)} bytes locally to {target_path}")
        return str(target_path)

    def download_file(self, key: str) -> bytes:
        path = self._resolve_path(key)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"Document key '{key}' not found in local storage.")
        with open(path, "rb") as f:
            return f.read()

    def delete_file(self, key: str) -> bool:
        path = self._resolve_path(key)
        if path.exists():
            path.unlink()
            logger.debug(f"Deleted local file at {path}")
            return True
        return False

    def file_exists(self, key: str) -> bool:
        path = self._resolve_path(key)
        return path.exists() and path.is_file()

    def health_check(self) -> bool:
        return self.base_dir.exists() and os.access(self.base_dir, os.W_OK)


class S3StorageClient(BaseStorageClient):
    """Production AWS S3 storage driver using boto3."""

    def __init__(self, bucket_name: Optional[str] = None):
        import boto3
        from botocore.config import Config

        self.bucket = bucket_name or settings.S3_BUCKET
        session_kwargs = {"region_name": settings.AWS_REGION}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            session_kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            session_kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY

        config = Config(retries={"max_attempts": 3, "mode": "standard"})
        client_kwargs = {"config": config}
        if settings.AWS_ENDPOINT_URL:
            client_kwargs["endpoint_url"] = settings.AWS_ENDPOINT_URL

        self.s3 = boto3.client("s3", **session_kwargs, **client_kwargs)
        logger.info(f"Initialized AWS S3StorageClient for bucket: {self.bucket}")

    def upload_file(self, file_bytes: bytes, key: str, content_type: str = "application/pdf") -> str:
        from botocore.exceptions import ClientError
        try:
            self.s3.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=file_bytes,
                ContentType=content_type,
            )
            return f"s3://{self.bucket}/{key}"
        except ClientError as e:
            logger.error(f"Failed to upload {key} to S3: {e}")
            raise

    def download_file(self, key: str) -> bytes:
        from botocore.exceptions import ClientError
        try:
            resp = self.s3.get_object(Bucket=self.bucket, Key=key)
            return resp["Body"].read()
        except ClientError as e:
            logger.error(f"Failed to download {key} from S3: {e}")
            raise

    def delete_file(self, key: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.s3.delete_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as e:
            logger.error(f"Failed to delete {key} from S3: {e}")
            return False

    def file_exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def health_check(self) -> bool:
        try:
            self.s3.head_bucket(Bucket=self.bucket)
            return True
        except Exception as e:
            logger.warning(f"S3 health check failed for bucket {self.bucket}: {e}")
            return False


def get_storage_client() -> BaseStorageClient:
    """Factory creating appropriate storage driver based on configuration."""
    if settings.USE_LOCAL_STORAGE:
        return LocalStorageClient()
    return S3StorageClient()
