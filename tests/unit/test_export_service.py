"""Orchestration tests for run_export_job — exercised entirely through the RendererPort/
Exporter Protocols with fakes, so these pass regardless of whether the real Playwright/
reportlab/pptx/Pillow implementations have landed yet (per the migration plan's test
strategy: assert on wire-level facts, not on which internal function ran).
"""
import pytest

from app.interfaces.exporter_port import ExportedFile
from app.schemas.enums import ExportFormat, JobStatus
from app.schemas.export import ExportRequest
from app.services.export import export_service
from app.services.export.export_service import run_export_job


class FakeExporter:
    def __init__(self, buffer=b"FAKE_PDF_BYTES", content_type="application/pdf", extension="pdf"):
        self.calls = []
        self._result = ExportedFile(buffer=buffer, content_type=content_type, extension=extension)

    async def assemble(self, result, ctx):
        self.calls.append((result, ctx))
        return self._result


@pytest.fixture
def captured_callbacks(monkeypatch):
    calls = []

    async def fake_report_progress(callback_url, payload, *, settings):
        calls.append({"callback_url": callback_url, "payload": payload, "settings": settings})

    monkeypatch.setattr(export_service, "report_progress", fake_report_progress)
    return calls


@pytest.fixture
def fake_pdf_exporter(monkeypatch):
    exporter = FakeExporter()
    monkeypatch.setitem(export_service.EXPORTERS, ExportFormat.PDF, exporter)
    return exporter


async def test_successful_pdf_export_reports_running_then_completed(
    fake_renderer, fake_storage, settings, captured_callbacks, fake_pdf_exporter
):
    request = ExportRequest(
        jobId="job-1",
        sketchId="sketch-1",
        sceneGraph={"slides": [{"id": "slide-1"}]},
        format=ExportFormat.PDF,
        slideIds=["slide-1"],
        callbackUrl="http://spring/internal/callbacks/exports",
    )

    await run_export_job(request, renderer=fake_renderer, settings=settings, backend=fake_storage)

    statuses = [c["payload"]["status"] for c in captured_callbacks]
    assert statuses == [JobStatus.RUNNING, JobStatus.COMPLETED]

    completed_payload = captured_callbacks[-1]["payload"]
    assert completed_payload["jobId"] == "job-1"
    assert completed_payload["result"]["filename"] == "job-1.pdf"
    assert completed_payload["result"]["contentType"] == "application/pdf"
    assert fake_pdf_exporter.calls, "exporter.assemble should have been called"
    assert len(fake_renderer.render_slides_calls) == 1


async def test_export_failure_reports_failed_with_error_message(
    fake_renderer, fake_storage, settings, captured_callbacks, monkeypatch
):
    class BrokenExporter:
        async def assemble(self, result, ctx):
            raise RuntimeError("boom")

    monkeypatch.setitem(export_service.EXPORTERS, ExportFormat.PDF, BrokenExporter())

    request = ExportRequest(
        jobId="job-2",
        sketchId="sketch-1",
        sceneGraph={"slides": [{"id": "slide-1"}]},
        format=ExportFormat.PDF,
        slideIds=["slide-1"],
        callbackUrl="http://spring/internal/callbacks/exports",
    )

    await run_export_job(request, renderer=fake_renderer, settings=settings, backend=fake_storage)

    statuses = [c["payload"]["status"] for c in captured_callbacks]
    assert statuses == [JobStatus.RUNNING, JobStatus.FAILED]
    assert "boom" in captured_callbacks[-1]["payload"]["error"]


async def test_pptx_format_dispatches_to_render_pptx_slides(
    fake_renderer, fake_storage, settings, captured_callbacks, monkeypatch
):
    monkeypatch.setitem(export_service.EXPORTERS, ExportFormat.PPTX, FakeExporter(extension="pptx"))

    request = ExportRequest(
        jobId="job-3",
        sketchId="sketch-1",
        sceneGraph={},
        format=ExportFormat.PPTX,
        slideIds=["slide-1"],
    )

    await run_export_job(request, renderer=fake_renderer, settings=settings, backend=fake_storage)

    assert len(fake_renderer.render_pptx_slides_calls) == 1
    assert len(fake_renderer.render_slides_calls) == 0
    # Schema default (150) must reach the renderer, same as the PDF/PNG branches.
    assert fake_renderer.render_pptx_slides_calls[0]["dpi"] == 150


async def test_pptx_forwards_explicit_dpi_to_render_pptx_slides(
    fake_renderer, fake_storage, settings, captured_callbacks, monkeypatch
):
    monkeypatch.setitem(export_service.EXPORTERS, ExportFormat.PPTX, FakeExporter(extension="pptx"))

    request = ExportRequest(
        jobId="job-4",
        sketchId="sketch-1",
        sceneGraph={},
        format=ExportFormat.PPTX,
        slideIds=["slide-1"],
        options={"dpi": 300},
    )

    await run_export_job(request, renderer=fake_renderer, settings=settings, backend=fake_storage)

    assert fake_renderer.render_pptx_slides_calls[0]["dpi"] == 300


def test_dpi_to_pixel_ratio_matches_pdf_png_formula():
    from app.services.rendering.playwright_renderer import dpi_to_pixel_ratio

    assert dpi_to_pixel_ratio(96) == 1.0
    assert dpi_to_pixel_ratio(150) == 150 / 96
    assert dpi_to_pixel_ratio(300) == 3.125
