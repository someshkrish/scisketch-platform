"""Dispatch for the 25 chart-rendering routes — port of graphs.py's
handle_chart_base64_request, driven by the CHART_BUILDERS registry instead of one
hand-written Flask route function per chart type.

Only the base64 variant is exposed. graphs.py's Flask app also had a plain
`/chart/{type}` route (returning raw PNG/SVG bytes via `send_file`), but confirmed dead: the
client only ever calls `/api/chart/{type}/base64` (grepped scisketch-client's source), and
Spring's `ChartController.java` only ever proxies `/chart/{type}/base64` — it has no route
for the plain variant at all. Removed rather than ported, per the "preserve exact behavior"
rule not extending to code with zero live callers.
"""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException

from app.config import Settings, get_settings
from app.dependencies.auth import require_caller
from app.dependencies.storage import get_storage_backend
from app.interfaces.storage_backend import StorageBackend
from app.schemas.chart import ChartRequestEnvelope
from app.schemas.chart_response import ChartBase64Response
from app.services.charts.registry import CHART_BUILDERS

log = logging.getLogger("scisketch_platform.charts")

router = APIRouter(dependencies=[Depends(require_caller("scisketch-server"))], tags=["charts"])


@router.post("/chart/{chart_type}/base64", response_model=ChartBase64Response)
def generate_chart_base64(
    chart_type: str,
    body: ChartRequestEnvelope,
    settings: Settings = Depends(get_settings),
    backend: StorageBackend = Depends(get_storage_backend),
) -> ChartBase64Response:
    if chart_type not in CHART_BUILDERS:
        raise HTTPException(status_code=404, detail="Not Found")
    builder = CHART_BUILDERS[chart_type]
    req_data = body.to_builder_dict()

    try:
        png_bytes = builder(req_data, "png")
    except Exception as exc:  # noqa: BLE001 - mirrors Flask's broad except -> 500 {"detail": ...}
        log.exception("Failed to generate base64 chart type=%s", chart_type)
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    s3_key = f"graphs/{uuid.uuid4().hex}.png"
    backend.save(bucket=settings.S3_BUCKET, key=s3_key, data=png_bytes, content_type="image/png")

    # This exact string shape ("key=" immediately before the raw, non-encoded key) is a wire
    # contract with Spring's ChartController — see ChartBase64Response's docstring.
    return ChartBase64Response(image=f"/api/datasets/image?key={s3_key}", format="png")
