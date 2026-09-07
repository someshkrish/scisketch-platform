"""Tests for the cross-field enforcement added to schemas/callback.py.

Spring's own validation of these payloads is inconsistent by field and by handler (a missing
s3Key on export COMPLETED is silently skipped; a missing thumbnailKey on thumbnail COMPLETED
is rejected with 400 -- confirmed by reading InternalCallbackController.java directly). Since
Spring can't be relied on to catch an incomplete payload, these models make it impossible to
construct one on this side in the first place.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.callback import ExportCallbackPayload, ExportResult, ThumbnailCallbackPayload
from app.schemas.enums import JobStatus


def test_export_completed_without_result_is_rejected():
    with pytest.raises(ValidationError, match="result is required"):
        ExportCallbackPayload(jobId="job-1", status=JobStatus.COMPLETED)


def test_export_completed_with_result_is_accepted():
    payload = ExportCallbackPayload(
        jobId="job-1",
        status=JobStatus.COMPLETED,
        result=ExportResult(contentType="application/pdf", sizeBytes=100, filename="x.pdf"),
    )
    assert payload.result is not None


def test_export_failed_without_error_is_rejected():
    with pytest.raises(ValidationError, match="error is required"):
        ExportCallbackPayload(jobId="job-1", status=JobStatus.FAILED)


def test_export_failed_with_error_is_accepted():
    payload = ExportCallbackPayload(jobId="job-1", status=JobStatus.FAILED, error="boom")
    assert payload.error == "boom"


def test_export_running_needs_neither_result_nor_error():
    payload = ExportCallbackPayload(jobId="job-1", status=JobStatus.RUNNING)
    assert payload.result is None
    assert payload.error is None


@pytest.mark.parametrize("missing_field", ["thumbnailKey", "sizeBytes", "contentType"])
def test_thumbnail_completed_missing_any_required_field_is_rejected(missing_field):
    fields = {"thumbnailKey": "sketches/u/s/thumbnail.png", "sizeBytes": 100, "contentType": "image/png"}
    fields[missing_field] = None

    with pytest.raises(ValidationError, match=missing_field):
        ThumbnailCallbackPayload(sketchId="s-1", status=JobStatus.COMPLETED, **fields)


def test_thumbnail_completed_with_all_fields_is_accepted():
    payload = ThumbnailCallbackPayload(
        sketchId="s-1",
        status=JobStatus.COMPLETED,
        thumbnailKey="sketches/u/s/thumbnail.png",
        sizeBytes=100,
        contentType="image/png",
    )
    assert payload.thumbnailKey is not None


def test_thumbnail_failed_without_error_is_rejected():
    with pytest.raises(ValidationError, match="error is required"):
        ThumbnailCallbackPayload(sketchId="s-1", status=JobStatus.FAILED)


def test_thumbnail_failed_with_error_is_accepted():
    payload = ThumbnailCallbackPayload(sketchId="s-1", status=JobStatus.FAILED, error="boom")
    assert payload.error == "boom"
