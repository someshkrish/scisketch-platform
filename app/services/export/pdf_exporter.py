"""Implements Exporter for ExportFormat.PDF via reportlab, porting
node-microservice/src/services/pdfExporter.js.

Preserved exactly: the px->pt conversion (pt = px * 72/96), one page per slide sized to the
slide's logical dimensions, tiled slides embed each tile at its own logical (x, y) offset with
the Y-flip (drawY = physicalH - pxToPt(tile.logicalY) - pxToPt(tile.logicalHeight)) needed
because PDF's origin is bottom-left while the browser canvas's is top-left, non-tiled slides
draw one full-page image, and the watermark is drawn on the PAGE after image(s) are placed —
this ordering is what makes it tile-agnostic, per pdfExporter.js's own comments.

Difference from the original worth noting explicitly (not a bug, a consequence of the
RendererPort contract): the original streams each tile to a temp file on disk
(`/tmp/tile_*.bin`) so pdfExporter can read-then-delete it, trimming Node process memory on
large tiled exports. RenderedTile.data carries tile bytes in memory directly instead — the
temp-file dance was an implementation detail of the Node worker's memory management, not
externally observable behavior, so nothing here reproduces it.
"""
from __future__ import annotations

import io
import logging

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as reportlab_canvas

from app.interfaces.exporter_port import ExportContext, ExportedFile
from app.interfaces.renderer_port import RenderResult
from app.services.export.watermark import PDF_FONT_NAME, draw_on_pdf_page

logger = logging.getLogger("scisketch_platform.export.pdf")

# Canvas logical pixels are always defined at 96 PPI (see posterConstants.js in the original).
# PDF points = inches x 72, inches = px / 96  ->  pt = px * (72/96) = px * 0.75
SCREEN_PPI = 96
PT_PER_INCH = 72


def _px_to_pt(px: float) -> float:
    return px * (PT_PER_INCH / SCREEN_PPI)


class PdfExporter:
    async def assemble(self, result: RenderResult, ctx: ExportContext) -> ExportedFile:
        slides = result.slides
        logger.info("Building PDF with %d slides...", len(slides))

        watermark_enabled = ctx.watermark
        if watermark_enabled:
            logger.info("Applying free-tier watermark to PDF pages...")

        buf = io.BytesIO()
        c = reportlab_canvas.Canvas(buf)

        for slide in slides:
            log_w = slide.logical_width or 1920
            log_h = slide.logical_height or 1080
            physical_w = _px_to_pt(log_w)
            physical_h = _px_to_pt(log_h)

            c.setPageSize((physical_w, physical_h))
            logger.info(
                "PDF page size: %.1fpt x %.1fpt (%.2fin x %.2fin)",
                physical_w,
                physical_h,
                physical_w / PT_PER_INCH,
                physical_h / PT_PER_INCH,
            )

            if slide.tiled:
                logger.info(
                    "Embedding tiled slide %s: tileCount=%d", slide.slide_id or "unknown", len(slide.tiles)
                )
                for tile in slide.tiles:
                    image = ImageReader(io.BytesIO(tile.data))

                    # tile coordinates are in logical pixels; convert to PDF points.
                    draw_y = physical_h - _px_to_pt(tile.logical_y) - _px_to_pt(tile.logical_height)

                    c.drawImage(
                        image,
                        _px_to_pt(tile.logical_x),
                        draw_y,
                        width=_px_to_pt(tile.logical_width),
                        height=_px_to_pt(tile.logical_height),
                        mask="auto",
                    )
            else:
                data_len = len(slide.data) if slide.data else 0
                logger.info(
                    "Embedding slide %s: isJpeg=%s, buffer=%d bytes",
                    slide.slide_id or "unknown",
                    slide.is_jpeg,
                    data_len,
                )
                image = ImageReader(io.BytesIO(slide.data))
                # Draw to fill the full page (already in points).
                c.drawImage(image, 0, 0, width=physical_w, height=physical_h, mask="auto")

            # Drawn on the PAGE, after its image(s) are placed, so this works identically
            # whether the slide arrived as one buffer or as N separately-embedded tiles. That
            # tile-agnosticism is the whole reason PDF gets a vector overlay instead of a
            # raster composite.
            if watermark_enabled:
                draw_on_pdf_page(c, PDF_FONT_NAME, physical_w, physical_h)

            c.showPage()

        c.save()
        pdf_bytes = buf.getvalue()

        return ExportedFile(buffer=pdf_bytes, content_type="application/pdf", extension="pdf")
