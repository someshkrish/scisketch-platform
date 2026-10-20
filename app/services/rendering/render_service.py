"""Synchronous one-image renders for Spring's import feature.

Unlike the export and thumbnail jobs (fire-and-forget with a callback), an import is a user
waiting on a dialog, so these return the PNG bytes directly and Spring stores them. Both reuse
the proven pipelines rather than adding new rendering code:

  * slides  -> `RendererPort.render_slides` (the same Playwright capture "Export PNG" uses,
               including its tiling of very large canvases) then `ImageExporter` to stitch tiles
               into one PNG. So a slide imported at 300 dpi is pixel-identical to exporting that
               slide as a PNG at 300 dpi.
  * charts  -> the chart builder registry, run inside `render_dpi_override` so the figure is
               re-drawn from the data at the requested dpi (sharp text/lines), not resized.
"""
from __future__ import annotations

import logging
from typing import Any

from app.interfaces.exporter_port import ExportContext
from app.interfaces.renderer_port import RendererPort
from app.services.charts.registry import CHART_BUILDERS
from app.services.export.image_exporter import ImageExporter
from app.services.rendering.browser_pool import bounded_queue_wait

logger = logging.getLogger("scisketch_platform.rendering.render_service")

_image_exporter = ImageExporter()


class UnknownChartType(ValueError):
    """The chart type slug is not in CHART_BUILDERS (mapped to 404 by the router)."""


async def render_slide_png(
    *, renderer: RendererPort, scene_graph: dict[str, Any], slide_id: str, dpi: float
) -> bytes:
    """One slide as a single PNG at `dpi` (96 = native size). Raises ValueError if nothing rendered."""
    with bounded_queue_wait():  # a person is waiting on this: answer "busy" rather than queue behind exports indefinitely
        result = await renderer.render_slides(
            scene_graph=scene_graph,
            slide_ids=[slide_id],
            dpi=dpi,
            img_format="PNG",
            pdf_quality=None,
            for_pdf=False,
            color_space="RGB (Screen)",
        )
    exported = await _image_exporter.assemble(result, ExportContext(job_id=f"render-{slide_id}", watermark=False, img_format="PNG"))
    if exported.content_type != "image/png":
        # More than one slide came back (should not happen for a single id): refuse rather than return a zip.
        raise ValueError("Expected exactly one rendered slide")
    return exported.buffer


async def measure_slide(*, renderer: RendererPort, scene_graph: dict[str, Any], slide_id: str) -> dict[str, Any]:
    """Where every object really is on one slide (see window.scisketchExport.measureSlide). Raises ValueError if it can't be measured."""
    with bounded_queue_wait():
        return await renderer.measure_slide(scene_graph=scene_graph, slide_id=slide_id)


def render_chart_png(
    *, chart_type: str, body: dict[str, Any], dpi: int, fig_width_in: float | None = None, fig_height_in: float | None = None, show_title: bool = True
) -> bytes:
    """One chart as a PNG re-drawn at `dpi`, optionally on a figure of the given size in inches (so text keeps its point size where the picture is
    placed: see `figure_override`) and optionally without a title. Synchronous and CPU-bound: call from a threadpool."""
    from app.services.charts.style import figure_override, render_dpi_override  # loads matplotlib: only chart requests pay for it

    if chart_type not in CHART_BUILDERS:
        raise UnknownChartType(chart_type)
    builder = CHART_BUILDERS[chart_type]
    with render_dpi_override(dpi), figure_override(fig_width_in, fig_height_in, show_title):
        return builder(body, "png")
