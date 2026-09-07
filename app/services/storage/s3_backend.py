"""S3-compatible backend (MinIO/R2/AWS) — implements the StorageBackend Protocol.

Consolidates what were three near-duplicate `get_s3_client()` functions (node's
storageService.js, utils' image_processing.py, utils' graphs.py) into one factory used
everywhere. `addressing_style: path` / `forcePathStyle: true` is required for MinIO/R2
compatibility — both original services set this; dropping it breaks local dev against MinIO.
"""
from __future__ import annotations

import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError

from app.config import Settings
from app.interfaces.storage_backend import SavedObject


def build_s3_client(settings: Settings):
    return boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
        region_name=settings.S3_REGION,
        config=BotoConfig(s3={"addressing_style": "path"}),
    )


class S3StorageBackend:
    def __init__(self, settings: Settings, client=None) -> None:
        self._settings = settings
        self._client = client or build_s3_client(settings)

    def ensure_bucket(self, bucket: str) -> None:
        try:
            self._client.create_bucket(Bucket=bucket)
        except ClientError:
            # Mirrors both original services: swallow "already exists"/permission-race errors.
            pass

    def save(self, *, bucket: str, key: str, data: bytes, content_type: str) -> SavedObject:
        self.ensure_bucket(bucket)
        self._client.put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type)
        return SavedObject(bucket=bucket, key=key, size_bytes=len(data), content_type=content_type)

    def load(self, *, bucket: str, key: str) -> bytes:
        response = self._client.get_object(Bucket=bucket, Key=key)
        return response["Body"].read()
