"""Orchestration for POST /internal/thumbnails — port of node-microservice/src/services/
thumbnailService.js's handleThumbnailRequest.

Framework-agnostic, same Repository/Service reasoning as export_service.py — testable via a
FakeRenderer through the RendererPort Protocol without any real Playwright involved.
"""
from __future__ import annotations

import logging
from typing import Any

from app.config import Settings
from app.interfaces.renderer_port import RendererPort
from app.interfaces.storage_backend import StorageBackend
from app.schemas.callback import ThumbnailCallbackPayload
from app.schemas.enums import JobStatus
from app.schemas.thumbnail import ThumbnailRequest
from app.services.callbacks.callback_client import report_progress
from app.services.storage.storage_service import save_thumbnail

logger = logging.getLogger("scisketch_platform.thumbnails")


def _resolve_slide_id(scene_graph: dict[str, Any]) -> str:
    """Port of thumbnailService.js's slide-selection logic: first layer id for a poster
    sketch, first slide id for a slide sketch, falling back to "poster-root"."""
    layers = scene_graph.get("layers")
    if layers:
        return layers[0]["id"]
    slides = scene_graph.get("slides")
    if slides:
        return slides[0]["id"]
    return "poster-root"


async def run_thumbnail_job(
    request: ThumbnailRequest,
    *,
    renderer: RendererPort,
    settings: Settings,
    backend: StorageBackend,
) -> None:
    slide_id = _resolve_slide_id(request.sceneGraph)
    key = request.customKey or f"sketches/{request.userId}/{request.sketchId}/thumbnail.png"

    try:
        png_bytes = await renderer.capture_thumbnail(
            scene_graph=request.sceneGraph, slide_id=slide_id, pixel_ratio=0.25
        )
        saved = save_thumbnail(
            backend=backend, settings=settings, key=key, file_bytes=png_bytes, content_type="image/png"
        )

        await report_progress(
            request.callbackUrl,
            ThumbnailCallbackPayload(
                sketchId=request.sketchId,
                status=JobStatus.COMPLETED,
                thumbnailKey=saved.s3_key,
                sizeBytes=saved.size_bytes,
                contentType=saved.content_type,
            ).model_dump(exclude_none=True),
            token=settings.EXPORT_CALLBACK_TOKEN,
        )
        logger.info("Thumbnail render for sketch %s finished successfully.", request.sketchId)

    except Exception as exc:  # noqa: BLE001 - mirrors thumbnailService.js's catch -> FAILED callback
        logger.exception("Thumbnail render for sketch %s failed", request.sketchId)
        await report_progress(
            request.callbackUrl,
            ThumbnailCallbackPayload(
                sketchId=request.sketchId, status=JobStatus.FAILED, error=str(exc)
            ).model_dump(exclude_none=True),
            token=settings.EXPORT_CALLBACK_TOKEN,
        )
