"""POST /chart/export-job — intentionally has NO auth dependency, matching the original
Flask route exactly (Spring sends no header here; the callbackToken rides inside the body,
used only outbound). See app.services.charts.export_job_service's module docstring.
"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends

from app.config import Settings, get_settings
from app.dependencies.storage import get_storage_backend
from app.interfaces.storage_backend import StorageBackend
from app.schemas.chart_export_job import ChartExportJobRequest
from app.services.charts.export_job_service import run_export_job

router = APIRouter(tags=["chart-export-job"])


@router.post("/chart/export-job", status_code=202)
async def export_job(
    body: ChartExportJobRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    backend: StorageBackend = Depends(get_storage_backend),
) -> dict:
    background_tasks.add_task(
        run_export_job,
        job_id=body.jobId,
        fmt=body.format,
        options=body.options,
        callback_url=body.callbackUrl,
        callback_token=body.callbackToken,
        bucket=body.bucket,
        settings=settings,
        backend=backend,
    )
    return {"status": "ACCEPTED"}
