"""Factory: builds the configured StorageBackend from Settings.

One place for this decision instead of an `if mode == "s3"` scattered across routers/services.
"""
from __future__ import annotations

from app.config import Settings
from app.interfaces.storage_backend import StorageBackend
from app.services.storage.local_backend import LocalStorageBackend
from app.services.storage.s3_backend import S3StorageBackend


def build_storage_backend(settings: Settings) -> StorageBackend:
    if settings.EXPORT_OUTPUT_MODE == "s3":
        return S3StorageBackend(settings)
    if settings.EXPORT_OUTPUT_MODE == "local":
        return LocalStorageBackend(settings.EXPORT_OUTPUT_DIR)
    raise ValueError(f"Unknown EXPORT_OUTPUT_MODE: {settings.EXPORT_OUTPUT_MODE}")


def safe_segment(value: str | None, fallback: str) -> str:
    """Port of storageService.js's safeSegment — strips a crafted jobId to safe chars so it
    cannot path-traverse out of the local output directory or corrupt an S3 key."""
    import re

    if not value:
        return fallback
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", str(value))
    return cleaned or fallback
