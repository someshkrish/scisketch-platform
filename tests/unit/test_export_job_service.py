"""Tests for run_export_job (app.services.charts.export_job_service) -- porting graphs.py's
run_async_export. Covers the /chart/export-job background task directly, independent of the
route layer (see tests/integration/test_chart_export_job_route.py for the route contract).
"""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app.schemas.enums import ChartExportFormat, JobStatus
from app.services.charts import export_job_service
from app.services.charts.export_job_service import run_export_job


def _png_bytes(size=(20, 20), rgba=(10, 20, 30, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, rgba).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def captured_callbacks(monkeypatch):
    calls = []

    async def fake_report_progress(callback_url, payload, *, token):
        calls.append({"callback_url": callback_url, "payload": payload, "token": token})

    monkeypatch.setattr(export_job_service, "report_progress", fake_report_progress)
    return calls


async def test_csv_export_uploads_to_body_supplied_bucket_and_reports_completed(
    fake_storage, settings, captured_callbacks
):
    await run_export_job(
        job_id="job-1",
        fmt=ChartExportFormat.CSV,
        options={"name": "my dataset", "columns": ["a", "b"], "data": [{"a": 1, "b": 2}, {"a": 3, "b": 4}]},
        callback_url="http://spring/internal/callbacks/exports",
        callback_token="body-supplied-token",
        bucket="a-custom-bucket",
        settings=settings,
        backend=fake_storage,
    )

    assert captured_callbacks[-1]["payload"]["status"] == JobStatus.COMPLETED
    result = captured_callbacks[-1]["payload"]["result"]
    assert result["filename"] == "my_dataset.csv"
    assert result["contentType"] == "text/csv"
    assert ("a-custom-bucket", "exports/job-1/my_dataset.csv") in fake_storage.objects

    csv_text = fake_storage.objects[("a-custom-bucket", "exports/job-1/my_dataset.csv")].decode()
    assert csv_text.splitlines()[0] == "a,b"
    assert "1,2" in csv_text


async def test_csv_export_defaults_bucket_when_omitted_is_caller_responsibility(fake_storage, settings, captured_callbacks):
    """The router (not this function) supplies the 'sketch-download' default per
    ChartExportJobRequest.bucket -- this test locks in that run_export_job itself always
    uses whatever bucket it's given, never a hardcoded fallback of its own."""
    await run_export_job(
        job_id="job-2",
        fmt=ChartExportFormat.CSV,
        options={"columns": [], "data": []},
        callback_url=None,
        callback_token=None,
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert ("sketch-download", "exports/job-2/dataset.csv") in fake_storage.objects


async def test_png_export_rescales_by_dpi_and_reports_completed(fake_storage, settings, captured_callbacks):
    source_key = "graphs/abc123.png"
    fake_storage.save(bucket=settings.S3_BUCKET, key=source_key, data=_png_bytes((100, 100)), content_type="image/png")

    await run_export_job(
        job_id="job-3",
        fmt=ChartExportFormat.PNG,
        options={"key": source_key, "dpi": 300, "filename": "my-graph"},
        callback_url="http://spring/x",
        callback_token="tok",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert captured_callbacks[-1]["payload"]["status"] == JobStatus.COMPLETED
    saved_bytes = fake_storage.objects[("sketch-download", "exports/job-3/my-graph.png")]
    resized = Image.open(io.BytesIO(saved_bytes))
    # dpi=300 vs the 150-dpi baseline -> scale factor 2x on a 100x100 source.
    assert resized.size == (200, 200)


async def test_png_export_accepts_key_equals_prefixed_and_url_encoded_key(fake_storage, settings, captured_callbacks):
    """Mirrors Spring's own base64-chart response convention (`?key=<key>`) and graphs.py's
    handling of it: strip a leading 'key=' and URL-decode the remainder before using it as
    the real S3 key."""
    real_key = "graphs/has space.png"
    fake_storage.save(bucket=settings.S3_BUCKET, key=real_key, data=_png_bytes(), content_type="image/png")

    await run_export_job(
        job_id="job-4",
        fmt=ChartExportFormat.PNG,
        options={"key": "/api/datasets/image?key=graphs%2Fhas%20space.png", "filename": "out"},
        callback_url="http://spring/x",
        callback_token="tok",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert captured_callbacks[-1]["payload"]["status"] == JobStatus.COMPLETED


async def test_jpeg_export_flattens_transparency_to_white(fake_storage, settings, captured_callbacks):
    source_key = "graphs/transparent.png"
    fake_storage.save(
        bucket=settings.S3_BUCKET, key=source_key, data=_png_bytes(rgba=(255, 0, 0, 0)), content_type="image/png"
    )

    await run_export_job(
        job_id="job-5",
        fmt=ChartExportFormat.JPEG,
        options={"key": source_key, "filename": "flat"},
        callback_url="http://spring/x",
        callback_token="tok",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    result = captured_callbacks[-1]["payload"]["result"]
    assert result["contentType"] == "image/jpeg"
    saved = fake_storage.objects[("sketch-download", "exports/job-5/flat.jpg")]
    img = Image.open(io.BytesIO(saved))
    assert img.mode == "RGB"  # JPEG has no alpha channel -- must have been flattened


async def test_grayscale_option_converts_image_mode(fake_storage, settings, captured_callbacks):
    source_key = "graphs/color.png"
    fake_storage.save(bucket=settings.S3_BUCKET, key=source_key, data=_png_bytes(), content_type="image/png")

    await run_export_job(
        job_id="job-6",
        fmt=ChartExportFormat.PNG,
        options={"key": source_key, "filename": "gray", "colorSpace": "Grayscale"},
        callback_url="http://spring/x",
        callback_token="tok",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    saved = fake_storage.objects[("sketch-download", "exports/job-6/gray.png")]
    img = Image.open(io.BytesIO(saved))
    assert img.mode == "L"


async def test_missing_key_reports_failed(fake_storage, settings, captured_callbacks):
    await run_export_job(
        job_id="job-7",
        fmt=ChartExportFormat.PNG,
        options={"filename": "no-key"},
        callback_url="http://spring/x",
        callback_token="tok",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert captured_callbacks[-1]["payload"]["status"] == JobStatus.FAILED
    assert "Missing key" in captured_callbacks[-1]["payload"]["error"]


async def test_source_key_not_found_reports_failed_not_raises(fake_storage, settings, captured_callbacks):
    await run_export_job(
        job_id="job-8",
        fmt=ChartExportFormat.PNG,
        options={"key": "graphs/does-not-exist.png", "filename": "x"},
        callback_url="http://spring/x",
        callback_token="tok",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert captured_callbacks[-1]["payload"]["status"] == JobStatus.FAILED


async def test_unsupported_format_reports_failed(fake_storage, settings, captured_callbacks):
    await run_export_job(
        job_id="job-9",
        fmt="tiff",  # not a member of ChartExportFormat -- exercises the else branch directly
        options={},
        callback_url="http://spring/x",
        callback_token="tok",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert captured_callbacks[-1]["payload"]["status"] == JobStatus.FAILED
    assert "Unsupported format" in captured_callbacks[-1]["payload"]["error"]


async def test_callback_uses_body_supplied_token_not_settings_token(fake_storage, settings, captured_callbacks):
    """This route has no inbound auth header (see module docstring) -- the outbound callback
    must authenticate with the CALLER-supplied token, not this service's own
    EXPORT_CALLBACK_TOKEN, since the two can legitimately differ."""
    assert settings.EXPORT_CALLBACK_TOKEN != "a-different-caller-supplied-token"

    await run_export_job(
        job_id="job-10",
        fmt=ChartExportFormat.CSV,
        options={"columns": [], "data": []},
        callback_url="http://spring/x",
        callback_token="a-different-caller-supplied-token",
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert captured_callbacks[-1]["token"] == "a-different-caller-supplied-token"


async def test_no_callback_url_is_a_silent_noop(fake_storage, settings, captured_callbacks):
    """report_progress itself no-ops on a missing callback_url; confirm run_export_job still
    completes the upload without raising when no callback is configured."""
    await run_export_job(
        job_id="job-11",
        fmt=ChartExportFormat.CSV,
        options={"columns": ["a"], "data": [{"a": 1}]},
        callback_url=None,
        callback_token=None,
        bucket="sketch-download",
        settings=settings,
        backend=fake_storage,
    )

    assert ("sketch-download", "exports/job-11/dataset.csv") in fake_storage.objects
