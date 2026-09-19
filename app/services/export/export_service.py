"""Orchestration for POST /internal/exports — port of node-microservice/src/services/
exportService.js's handleExportRequest/processJob.

Deliberately framework-agnostic (no FastAPI imports) per the Repository/Service layering
pattern — this is exercised directly in tests via a FakeRenderer/FakeExporter through the
RendererPort/Exporter Protocols, with no Playwright or reportlab required to test the
orchestration logic (timeout handling, callback sequencing, format dispatch) in isolation.
"""
from __future__ import annotations

import asyncio
import logging

from app.config import Settings
from app.interfaces.exporter_port import ExportContext
from app.interfaces.renderer_port import RendererPort
from app.interfaces.storage_backend import StorageBackend
from app.schemas.callback import ExportCallbackPayload, ExportResult
from app.schemas.enums import ExportFormat, JobStatus
from app.schemas.export import ExportRequest
from app.services.callbacks.callback_client import report_progress
from app.services.export.registry import EXPORTERS
from app.services.storage.storage_service import save_export_file

logger = logging.getLogger("scisketch_platform.export")

# Matches exportService.js's 5-minute max job timeout.
JOB_TIMEOUT_SECONDS = 5 * 60

# All parameters after * must be passed using their parameter names (keyword arguments) during invokation
async def run_export_job(
    request: ExportRequest,
    *,
    renderer: RendererPort,
    settings: Settings,
    backend: StorageBackend,
) -> None:
    job_id = request.jobId
    callback_url = request.callbackUrl

    await report_progress(
        callback_url,
        ExportCallbackPayload(jobId=job_id, status=JobStatus.RUNNING).model_dump(exclude_none=True),
        settings=settings,
    )

    try:
        exported_file = await asyncio.wait_for(
            _do_export(request, renderer=renderer),
            timeout=JOB_TIMEOUT_SECONDS,
        )
        saved_file = save_export_file(
            backend=backend,
            settings=settings,
            job_id=job_id,
            file_bytes=exported_file.buffer,
            extension=exported_file.extension,
            content_type=exported_file.content_type,
        )

        await report_progress(
            callback_url,
            ExportCallbackPayload(
                jobId=job_id,
                status=JobStatus.COMPLETED,
                result=ExportResult(
                    s3Key=saved_file.s3_key,
                    filename=saved_file.filename,
                    contentType=saved_file.content_type,
                    sizeBytes=saved_file.size_bytes,
                ),
            ).model_dump(exclude_none=True),
            settings=settings,
        )
        logger.info("Job %s completed successfully.", job_id)

    except Exception as exc:  # noqa: BLE001 - mirrors exportService.js's catch -> 'failed' callback
        logger.exception("Job %s failed during processing", job_id)
        await report_progress(
            callback_url,
            ExportCallbackPayload(jobId=job_id, status=JobStatus.FAILED, error=str(exc)).model_dump(
                exclude_none=True
            ),
            settings=settings,
        )


async def _do_export(request: ExportRequest, *, renderer: RendererPort):
    fmt = request.format
    options = request.options

    if fmt == ExportFormat.PDF:
        result = await renderer.render_slides(
            scene_graph=request.sceneGraph,
            slide_ids=request.slideIds,
            dpi=options.dpi,
            img_format=options.imgFormat,
            pdf_quality=options.pdfQuality,
            for_pdf=True,
            color_space=options.colorSpace,
        )
    elif fmt == ExportFormat.PPTX:
        result = await renderer.render_pptx_slides(
            scene_graph=request.sceneGraph,
            slide_ids=request.slideIds,
            grayscale=options.colorSpace == "Grayscale",
            dpi=options.dpi,
        )
    elif fmt in (ExportFormat.PNG, ExportFormat.IMAGES):
        result = await renderer.render_slides(
            scene_graph=request.sceneGraph,
            slide_ids=request.slideIds,
            dpi=options.dpi,
            img_format=options.imgFormat,
            pdf_quality=options.pdfQuality,
            for_pdf=False,
            color_space=options.colorSpace,
        )
    else:  # unreachable — ExportFormat enum already constrains this at the schema boundary
        raise ValueError(f"Unsupported format: {fmt}")

    exporter = EXPORTERS[fmt]
    ctx = ExportContext(job_id=request.jobId, watermark=options.watermark, img_format=options.imgFormat)
    return await exporter.assemble(result, ctx)
