"""High-level save operations preserving Node's exact bucket/key conventions.

Ported from node-microservice/src/services/storageService.js. Spring's persisted FileAsset
rows depend on these key shapes — see migration plan Context section — so they are preserved
exactly: `exports/{jobId}/{filename}` in S3_BUCKET_DOWNLOAD ("sketch-download"), and
thumbnails at a caller-given key (default `sketches/{userId}/{sketchId}/thumbnail.png`) in
S3_BUCKET ("protein-assets").
"""
from __future__ import annotations

from dataclasses import dataclass

from app.config import Settings
from app.interfaces.storage_backend import StorageBackend
from app.services.storage.factory import safe_segment


@dataclass(frozen=True, slots=True)
class SavedExportFile:
    filename: str
    content_type: str
    size_bytes: int
    s3_key: str | None = None
    local_path: str | None = None


@dataclass(frozen=True, slots=True)
class SavedThumbnail:
    s3_key: str
    content_type: str
    size_bytes: int


def save_export_file(
    *,
    backend: StorageBackend,
    settings: Settings,
    job_id: str,
    file_bytes: bytes,
    extension: str,
    content_type: str,
) -> SavedExportFile:
    safe_job_id = safe_segment(job_id, "export")
    safe_ext = safe_segment(extension, "bin")
    filename = f"{safe_job_id}.{safe_ext}"

    if settings.EXPORT_OUTPUT_MODE == "local":
        saved = backend.save(bucket=settings.S3_BUCKET_DOWNLOAD, key=filename, data=file_bytes, content_type=content_type)
        return SavedExportFile(
            filename=filename,
            content_type=content_type,
            size_bytes=len(file_bytes),
            local_path=saved.local_path,
        )

    s3_key = f"exports/{safe_job_id}/{filename}"
    backend.save(bucket=settings.S3_BUCKET_DOWNLOAD, key=s3_key, data=file_bytes, content_type=content_type)
    return SavedExportFile(
        filename=filename,
        content_type=content_type,
        size_bytes=len(file_bytes),
        s3_key=s3_key,
    )


def save_thumbnail(
    *,
    backend: StorageBackend,
    settings: Settings,
    key: str,
    file_bytes: bytes,
    content_type: str = "image/png",
) -> SavedThumbnail:
    backend.save(bucket=settings.S3_BUCKET, key=key, data=file_bytes, content_type=content_type)
    return SavedThumbnail(s3_key=key, content_type=content_type, size_bytes=len(file_bytes))
