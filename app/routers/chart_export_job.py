"""POST /chart/export-job.

The original Flask route had no inbound auth header at all (Spring sent none; a body-supplied
`callbackToken` was used only outbound) -- a pre-existing gap, now closed: this route gets the
same require_caller dependency as every other internal route, and the outbound callback signs
itself via callback_client.report_progress like everywhere else, so there's no more reason for
Spring to pass a callback token in the body (see export_job_service.py).
"""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends

from app.config import Settings, get_settings
from app.dependencies.auth import require_caller
from app.dependencies.storage import get_storage_backend
from app.interfaces.storage_backend import StorageBackend
from app.schemas.chart_export_job import ChartExportJobRequest
from app.services.charts.export_job_service import run_export_job

router = APIRouter(dependencies=[Depends(require_caller("scisketch-server"))], tags=["chart-export-job"])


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
        bucket=body.bucket,
        settings=settings,
        backend=backend,
    )
    return {"status": "ACCEPTED"}
