"""Port & Adapter: isolates callers (exports/thumbnails routers) from Playwright specifically.

`PlaywrightRenderer` (app.services.rendering.playwright_renderer) is the only implementation
today, but routers and the export/thumbnail services depend on this Protocol so a future
rendering approach doesn't ripple through call sites, and so tests can substitute a
`FakeRenderer` via FastAPI's `dependency_overrides` instead of mocking Playwright internals.

Field shapes here are an internal representation, not a wire contract — Spring never sees
this, only the final PDF/PPTX/image bytes the Exporter implementations produce from it. The
fields are chosen to carry everything node-microservice's pdfExporter.js/imageExporter.js
need: pdfExporter positions each tile using LOGICAL x/y/width/height (it converts px→pt
itself), while imageExporter's Sharp stitch step positions tiles using PHYSICAL (pixel-ratio-
scaled) x/y offsets against the slide's overall physical_width/physical_height — both are
carried on `RenderedTile`/`RenderedSlide` so either exporter can use whichever it needs.
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


class RenderedTile(BaseModel):
    # Logical (96-PPI canvas) coordinates — what pdfExporter's px→pt conversion needs.
    logical_x: float
    logical_y: float
    logical_width: float
    logical_height: float
    # Physical (pixel-ratio-scaled) offsets — what imageExporter's Sharp/Pillow stitch needs.
    physical_x: int
    physical_y: int
    mime_type: str
    data: bytes


class RenderedSlide(BaseModel):
    """One slide's captured output — either a single full-canvas capture or a set of tiles."""

    slide_id: str
    title: str
    logical_width: float
    logical_height: float
    tiled: bool = False
    # Non-tiled capture:
    data: bytes | None = None
    mime_type: str | None = None
    is_jpeg: bool = False
    # Tiled capture:
    physical_width: int | None = None
    physical_height: int | None = None
    tiles: list[RenderedTile] = []
    # True when the slide's background is a solid, opaque colour: its stitched picture needs no alpha channel (a quarter less memory).
    opaque: bool = False
    # Only populated by render_pptx_slides(): the slide's real page size in EMU, so the deck's page
    # matches the coordinates the frontend generated (falls back to the fixed 1920x1080 page).
    pptx_emu_w: int | None = None
    pptx_emu_h: int | None = None
    # Only populated by render_pptx_slides(): frontend-generated OOXML + media for this slide.
    pptx_xml: str | None = None
    pptx_media: list["PptxMediaFile"] = []


class PptxMediaFile(BaseModel):
    name: str
    r_id: str
    data: bytes


class RenderResult(BaseModel):
    slides: list[RenderedSlide]


@runtime_checkable
class RendererPort(Protocol):
    async def render_slides(
        self,
        *,
        scene_graph: dict[str, Any],
        slide_ids: list[str],
        dpi: float,
        img_format: str,
        pdf_quality: float | None,
        for_pdf: bool,
        color_space: str,
    ) -> RenderResult:
        """Drives window.scisketchExport to capture PNG/JPEG (optionally tiled) per slide."""
        ...

    async def render_pptx_slides(
        self, *, scene_graph: dict[str, Any], slide_ids: list[str], grayscale: bool, dpi: float
    ) -> RenderResult:
        """Drives window.scisketchExport.capturePptxSlide() per slide."""
        ...

    async def measure_slide(self, *, scene_graph: dict[str, Any], slide_id: str) -> dict[str, Any]:
        """Drives window.scisketchExport.measureSlide(): where every object really is on the rendered slide (bounds,
        wrapped text, draw order, the colour behind each text). Used by Spring's slide lint."""
        ...

    async def capture_thumbnail(
        self, *, scene_graph: dict[str, Any], slide_id: str, pixel_ratio: float = 0.25
    ) -> bytes:
        """Captures a single low-res PNG of the given slide/layer.

        `slide_id` selection (first layer/slide id, falling back to "poster-root") is
        orchestration logic, not Playwright-specific — it lives in
        app.services.rendering.thumbnail_service, not here.
        """
        ...
