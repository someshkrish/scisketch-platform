"""POST /internal/slides/render and POST /internal/charts/render -- synchronous single-image
renders for Spring's import feature (see app/services/rendering/render_service.py).

Both answer with the raw PNG bytes (`image/png`) so Spring can store the file itself under the
importing user, rather than this service writing an object Spring would then have to find and
register. Both are internal-only: the same signed-token caller check as every other route here.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Response

from app.dependencies.auth import require_caller
from app.dependencies.renderer import get_renderer
from app.interfaces.renderer_port import RendererPort
from app.schemas.rendition import ChartRenderRequest, SlideMeasureRequest, SlideRenderRequest
from app.services.rendering.browser_pool import RendererBusy
from app.services.rendering.render_service import UnknownChartType, measure_slide, render_chart_png, render_slide_png

logger = logging.getLogger("scisketch_platform.rendering.renditions")

def _busy(exc: RendererBusy) -> HTTPException:
    logger.warning("Renderer busy: %s", exc)
    return HTTPException(status_code=503, detail="The renderer is busy; try again shortly", headers={"Retry-After": "10"})


router = APIRouter(dependencies=[Depends(require_caller("scisketch-server"))], tags=["renditions"])


@router.post("/internal/slides/render", response_class=Response, responses={200: {"content": {"image/png": {}}}})
async def render_slide(body: SlideRenderRequest, renderer: RendererPort = Depends(get_renderer)) -> Response:
    try:
        png = await render_slide_png(
            renderer=renderer, scene_graph=body.sceneGraph, slide_id=body.slideId, dpi=body.dpi
        )
    except RendererBusy as exc:
        raise _busy(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png")


@router.post("/internal/slides/measure")
async def measure_slide_route(body: SlideMeasureRequest, renderer: RendererPort = Depends(get_renderer)) -> dict:
    """The drawn geometry of one slide as JSON (bounds, wrapped text, z-order, colour behind each text), for Spring's slide lint."""
    try:
        return await measure_slide(renderer=renderer, scene_graph=body.sceneGraph, slide_id=body.slideId)
    except RendererBusy as exc:
        raise _busy(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# A plain `def` (not async): matplotlib is CPU-bound and blocking, so FastAPI runs it in its
# threadpool, the same as the existing /chart/{type}/base64 route.
@router.post("/internal/charts/render", response_class=Response, responses={200: {"content": {"image/png": {}}}})
def render_chart(body: ChartRenderRequest) -> Response:
    try:
        png = render_chart_png(
            chart_type=body.chartType, body=body.body, dpi=body.dpi, fig_width_in=body.figWidthIn, fig_height_in=body.figHeightIn, show_title=body.showTitle
        )
    except UnknownChartType as exc:
        raise HTTPException(status_code=404, detail="Not Found") from exc
    except Exception as exc:  # noqa: BLE001 - same shape as the base64 route: builder failure -> 422/500 detail
        logger.exception("Failed to render chart type=%s", body.chartType)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content=png, media_type="image/png")
