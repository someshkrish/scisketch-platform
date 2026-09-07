"""DI seam for StorageBackend — tests override this via FastAPI's dependency_overrides
instead of monkeypatching boto3 or the filesystem.

Builds a fresh backend per request, matching the original services' behavior (both
node's getS3Client() and Flask's get_s3_client() constructed a new client per-request too —
this is not a regression, just preserved as-is rather than introducing new caching semantics
during a wire-compat migration).
"""
from __future__ import annotations

from fastapi import Depends

from app.config import Settings, get_settings
from app.interfaces.storage_backend import StorageBackend
from app.services.storage.factory import build_storage_backend


def get_storage_backend(settings: Settings = Depends(get_settings)) -> StorageBackend:
    return build_storage_backend(settings)
