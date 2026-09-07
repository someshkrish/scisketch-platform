"""Port & Adapter: abstracts local-disk vs S3-compatible object storage.

Any router/service that needs to persist bytes depends on this Protocol, never on boto3 or
the filesystem directly — the concrete backend is chosen once, in
`app.services.storage.factory.build_storage_backend`, and injected via
`app.dependencies.storage.get_storage_backend`.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class StorageBackend(Protocol):
    """A destination for export/thumbnail/asset bytes.

    `bucket` is only meaningful for backends that have the concept (S3); a local backend
    accepts and ignores it (kept in the signature so callers don't need to branch on backend
    kind — that branching is exactly what this Protocol exists to eliminate).
    """

    def save(self, *, bucket: str, key: str, data: bytes, content_type: str) -> "SavedObject":
        ...

    def load(self, *, bucket: str, key: str) -> bytes:
        ...

    def ensure_bucket(self, bucket: str) -> None:
        ...


class SavedObject:
    """Result of a `StorageBackend.save()` call — enough for callers to build a callback payload."""

    __slots__ = ("bucket", "key", "size_bytes", "content_type", "local_path")

    def __init__(
        self,
        *,
        bucket: str,
        key: str,
        size_bytes: int,
        content_type: str,
        local_path: str | None = None,
    ) -> None:
        self.bucket = bucket
        self.key = key
        self.size_bytes = size_bytes
        self.content_type = content_type
        self.local_path = local_path
