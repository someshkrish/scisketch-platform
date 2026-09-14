from fastapi import APIRouter, Depends, HTTPException

from app.config import Settings, get_settings
from app.dependencies.auth import require_caller
from app.dependencies.storage import get_storage_backend
from app.interfaces.storage_backend import StorageBackend
from app.schemas.image_processing import ProcessImageRequest, ProcessImageResponse
from app.services.images.image_processing_service import ImageTooLargeError, process_image

router = APIRouter(dependencies=[Depends(require_caller("scisketch-server"))], tags=["image-processing"])


@router.post("/process", response_model=ProcessImageResponse)
def process(
    body: ProcessImageRequest,
    settings: Settings = Depends(get_settings),
    backend: StorageBackend = Depends(get_storage_backend),
) -> ProcessImageResponse:
    pdb_id = body.pdbId or "unknown"
    try:
        result = process_image(backend=backend, settings=settings, original_key=body.key)
    except ImageTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - mirrors Flask's broad except -> 500 {status, message}
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return ProcessImageResponse(
        original_key=result.original_key,
        original_size=result.original_size,
        thumb_md_key=result.thumb_md_key,
        thumb_md_size=result.thumb_md_size,
        thumb_sm_key=result.thumb_sm_key,
        thumb_sm_size=result.thumb_sm_size,
        pdbId=pdb_id,
    )
