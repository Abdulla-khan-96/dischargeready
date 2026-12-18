from typing import Protocol
import time

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import Settings


class StorageBackend(Protocol):
    """Interface for storing and generating short-lived links to case documents."""

    def ensure_ready(self) -> None:
        """Verify or initialize the backing bucket/container."""

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        """Upload raw bytes to object storage under `key`."""

    def get_object(self, key: str) -> bytes:
        """Download raw bytes for `key` from object storage."""

    def get_presigned_url(self, key: str, filename: str, expires_in: int) -> str:
        """Return a short-lived download URL for `key`."""


class S3StorageBackend:
    """S3-compatible object storage backend (MinIO in local Docker, S3 in cloud)."""

    def __init__(self, settings: Settings) -> None:
        self._bucket = settings.s3_bucket
        config = Config(signature_version="s3v4", s3={"addressing_style": "path"})
        self._internal_client: BaseClient = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=config,
        )
        self._public_client: BaseClient = boto3.client(
            "s3",
            endpoint_url=settings.s3_public_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
            config=config,
        )

    def ensure_ready(self) -> None:
        last_error: Exception | None = None
        for attempt in range(10):
            try:
                self._internal_client.head_bucket(Bucket=self._bucket)
                return
            except ClientError as exc:
                error_code = str(exc.response.get("Error", {}).get("Code", ""))
                if error_code in {"404", "NoSuchBucket"}:
                    self._internal_client.create_bucket(Bucket=self._bucket)
                    return
                last_error = exc
            except Exception as exc:
                last_error = exc
            time.sleep(min(2.0, 0.5 * (attempt + 1)))
        if last_error is not None:
            raise last_error

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        self._internal_client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    def get_object(self, key: str) -> bytes:
        response = self._internal_client.get_object(Bucket=self._bucket, Key=key)
        body = response["Body"].read()
        if not isinstance(body, bytes):
            raise TypeError("Unexpected non-bytes body from object storage")
        return body

    def get_presigned_url(self, key: str, filename: str, expires_in: int) -> str:
        safe_disposition = f'inline; filename="{filename}"'
        url: str = self._public_client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self._bucket,
                "Key": key,
                "ResponseContentDisposition": safe_disposition,
            },
            ExpiresIn=expires_in,
        )
        return url


class InMemoryStorageBackend:
    """In-memory storage adapter used in automated unit and API tests."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def ensure_ready(self) -> None:
        return

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = (data, content_type)

    def get_object(self, key: str) -> bytes:
        if key not in self.objects:
            raise KeyError(f"Object not found: {key}")
        return self.objects[key][0]

    def get_presigned_url(self, key: str, filename: str, expires_in: int) -> str:
        if key not in self.objects:
            raise KeyError(f"Object not found: {key}")
        return f"https://storage.test.local/{key}?filename={filename}&expires={expires_in}"
