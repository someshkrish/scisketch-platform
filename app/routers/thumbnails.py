from fastapi import APIRouter, BackgroundTasks, Depends

from app.config import Settings, get_settings
from app.dependencies.auth import require_caller
from app.dependencies.renderer import get_renderer
from app.dependencies.storage import get_storage_backend
from app.interfaces.renderer_port import RendererPort
from app.interfaces.storage_backend import StorageBackend
from app.schemas.thumbnail import ThumbnailRequest
from app.services.rendering.thumbnail_service import run_thumbnail_job

router = APIRouter(dependencies=[Depends(require_caller("scisketch-server"))], tags=["thumbnails"])


@router.post("/internal/thumbnails", status_code=202)
async def create_thumbnail(
    body: ThumbnailRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    backend: StorageBackend = Depends(get_storage_backend),
    renderer: RendererPort = Depends(get_renderer),
) -> dict:
    background_tasks.add_task(run_thumbnail_job, body, renderer=renderer, settings=settings, backend=backend)
    return {"accepted": True, "sketchId": body.sketchId}
