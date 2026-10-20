"""POST /internal/proteins/render -- one PDB / mmCIF structure drawn with Mol* as a PNG (Spring's MCP protein tools).

Answers with the raw PNG bytes (`image/png`) and the structure's summary (atom / chain counts) in `X-Protein-Info` as JSON, so Spring stores
the picture itself, as it does for slide and chart renders. Internal-only: same signed-token caller check as every other route here.
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Response

from app.dependencies.auth import require_caller
from app.dependencies.protein_renderer import get_protein_renderer
from app.schemas.protein import ProteinRenderRequest
from app.services.rendering.browser_pool import RendererBusy, bounded_queue_wait
from app.services.rendering.protein_renderer import ProteinRenderError, ProteinRenderer

logger = logging.getLogger("scisketch_platform.rendering.proteins")

router = APIRouter(dependencies=[Depends(require_caller("scisketch-server"))], tags=["proteins"])


@router.post("/internal/proteins/render", response_class=Response, responses={200: {"content": {"image/png": {}}}})
async def render_protein(body: ProteinRenderRequest, renderer: ProteinRenderer = Depends(get_protein_renderer)) -> Response:
    try:
        with bounded_queue_wait():
            png, info = await renderer.render(body)
    except RendererBusy as exc:
        logger.warning("Renderer busy for protein %s: %s", body.label, exc)
        raise HTTPException(status_code=503, detail="The renderer is busy; try again shortly", headers={"Retry-After": "10"}) from exc
    except ProteinRenderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except asyncio.TimeoutError as exc:
        logger.warning("Protein render timed out for %s", body.label)
        raise HTTPException(status_code=504, detail="The structure took too long to draw") from exc
    safe_info = {k: info.get(k) for k in ("atomCount", "chainCount", "chains")}
    return Response(content=png, media_type="image/png", headers={"X-Protein-Info": json.dumps(safe_info)})
