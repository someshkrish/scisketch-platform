"""Outbound payloads this service POSTs to Spring's InternalCallbackController.

Closed models — we author both ends (this service and, per the migration plan's read of
InternalCallbackController.java, the exact keys Spring reads from its raw `Map<String,Object>`
payload). Field names must match byte-for-byte; casing of `status` does not matter to Spring
(confirmed case-insensitive) but this service always emits JobStatus's canonical uppercase form.

ENFORCEMENT NOTE: Spring's own validation of these payloads is inconsistent by field and by
handler — confirmed by reading InternalCallbackController.java directly: a missing/blank
`s3Key` on a COMPLETED export callback is silently skipped (job still marked COMPLETED, no
FileAsset registered, no error surfaced), while a missing `thumbnailKey` on a COMPLETED
thumbnail callback is rejected with 400 — two different behaviors in the same controller
class. `sizeBytes`/size fields default to 0 in Java if absent or the wrong JSON type, never
rejected, in both handlers. Since Spring cannot be relied on to catch an incomplete payload,
the `model_validator`s below make it impossible to CONSTRUCT one on this side: a COMPLETED
payload without its result data, or a FAILED payload without an error message, raises a
Pydantic `ValidationError` immediately, before any HTTP call is made — turning a silent
under-registration on the Spring side into an immediate, loud failure on this side instead.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from app.schemas.enums import JobStatus


class ExportResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Optional: node's storageService.saveFile() only sets s3Key in "s3" output mode; in
    # "local" mode the field is absent from the JS object entirely (JSON.stringify drops
    # undefined-valued keys), and InternalCallbackController.java already tolerates a
    # missing/blank s3Key (it just skips registering a FileAsset in that case).
    s3Key: str | None = None
    contentType: str
    sizeBytes: int
    filename: str


class ExportCallbackPayload(BaseModel):
    """POSTed to {SPRING_APPLICATION_URL}/internal/callbacks/exports."""

    model_config = ConfigDict(extra="forbid")

    jobId: str
    status: JobStatus
    result: ExportResult | None = None
    error: str | None = None
    message: str | None = None

    @model_validator(mode="after")
    def _result_and_error_match_status(self) -> "ExportCallbackPayload":
        if self.status == JobStatus.COMPLETED and self.result is None:
            raise ValueError("result is required when status is COMPLETED")
        if self.status == JobStatus.FAILED and not self.error:
            raise ValueError("error is required when status is FAILED")
        return self


class ThumbnailCallbackPayload(BaseModel):
    """POSTed to {SPRING_APPLICATION_URL}/internal/callbacks/thumbnail."""

    model_config = ConfigDict(extra="forbid")

    sketchId: str
    status: JobStatus
    thumbnailKey: str | None = None
    sizeBytes: int | None = None
    contentType: str | None = None
    error: str | None = None

    @model_validator(mode="after")
    def _fields_match_status(self) -> "ThumbnailCallbackPayload":
        if self.status == JobStatus.COMPLETED:
            missing = [
                name
                for name, value in (
                    ("thumbnailKey", self.thumbnailKey),
                    ("sizeBytes", self.sizeBytes),
                    ("contentType", self.contentType),
                )
                if value is None
            ]
            if missing:
                raise ValueError(f"{', '.join(missing)} required when status is COMPLETED")
        if self.status == JobStatus.FAILED and not self.error:
            raise ValueError("error is required when status is FAILED")
        return self
