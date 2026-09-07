"""Local-disk backend — implements the StorageBackend Protocol.

Direct port of storageService.js's `local` EXPORT_OUTPUT_MODE branch. `bucket` is accepted
and ignored (kept in the signature so callers never need to branch on backend kind).
"""
from __future__ import annotations

import os

from app.interfaces.storage_backend import SavedObject


class LocalStorageBackend:
    def __init__(self, output_dir: str) -> None:
        self._output_dir = output_dir

    def ensure_bucket(self, bucket: str) -> None:
        os.makedirs(self._output_dir, exist_ok=True)

    def save(self, *, bucket: str, key: str, data: bytes, content_type: str) -> SavedObject:
        self.ensure_bucket(bucket)
        # Mirrors storageService.js: flatten any "/" in the key into the filename itself,
        # since this is a flat local directory, not a bucket with real path hierarchy.
        safe_name = key.replace("/", "_")
        local_path = os.path.join(self._output_dir, safe_name)
        with open(local_path, "wb") as f:
            f.write(data)
        return SavedObject(
            bucket=bucket,
            key=key,
            size_bytes=len(data),
            content_type=content_type,
            local_path=local_path,
        )

    def load(self, *, bucket: str, key: str) -> bytes:
        safe_name = key.replace("/", "_")
        with open(os.path.join(self._output_dir, safe_name), "rb") as f:
            return f.read()
