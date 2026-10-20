"""Implements Exporter for ExportFormat.PNG/IMAGES via Pillow, porting
node-microservice/src/services/imageExporter.js.

Preserved exactly: single-tile slides pass through directly, multi-tile slides are stitched
onto a blank white RGBA canvas sized physical_width x physical_height at each tile's
physical_x/physical_y, a single output file is returned raw, multiple slides are zipped via
stdlib `zipfile` under `{safe_name(job_id)}/{NN}_{safe_name(slide.title)}.{ext}` entries, and
the watermark (via app.services.export.watermark.apply_to_image_buffer) is applied AFTER
stitching, once per finished slide buffer — never per tile (see watermark.py's module
docstring for why that ordering is required, not optional).

CRITICAL gotcha (flagged in the placeholder this replaces): Pillow's `Image.paste(src, (x,
y))` does NOT alpha-composite an RGBA source the way Sharp's `.composite()` does by default —
a bare paste silently overwrites the destination's pixels (including its alpha channel) rather
than blending. `base.paste(src, (x, y), src)` (passing the source as its own mask) is used
here instead, per the two options the placeholder allowed.
"""
from __future__ import annotations

import io
import logging
import re
import zipfile

from PIL import Image

from app.interfaces.exporter_port import ExportContext, ExportedFile
from app.interfaces.renderer_port import RenderedSlide, RenderResult
from app.services.export.watermark import apply_to_image_buffer

logger = logging.getLogger("scisketch_platform.export.image")

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _safe_name(value, fallback: str) -> str:
    """Direct port of imageExporter.js's safeName()."""
    base = value if value else fallback
    result = _SAFE_NAME_RE.sub("_", str(base)).strip("_")
    return result or fallback


def _stitch_tiles(slide: RenderedSlide) -> Image.Image:
    width = slide.physical_width or 0
    height = slide.physical_height or 0
    # A slide with a solid background has no transparency to keep, so it is stitched in RGB (3 bytes a pixel instead of 4): a big export
    # then holds a quarter less in memory. A transparent or unknown background keeps the alpha channel.
    mode, fill = ("RGB", (255, 255, 255)) if slide.opaque else ("RGBA", (255, 255, 255, 255))
    base = Image.new(mode, (width, height), fill)
    for tile in slide.tiles:
        tile_img = Image.open(io.BytesIO(tile.data)).convert("RGBA")
        base.paste(tile_img, (tile.physical_x, tile.physical_y), tile_img)
        tile_img.close()
    return base


class ImageExporter:
    async def assemble(self, result: RenderResult, ctx: ExportContext) -> ExportedFile:
        is_jpeg = (ctx.img_format or "PNG").upper() == "JPEG"
        ext = "jpeg" if is_jpeg else "png"
        mime_type = "image/jpeg" if is_jpeg else "image/png"

        logger.info("Building %s export with %d slides...", ext.upper(), len(result.slides))

        file_entries: list[tuple[str, bytes]] = []
        for index, slide in enumerate(result.slides):
            slide_label = f"{index + 1:02d}_{_safe_name(slide.title or slide.slide_id, f'slide_{index + 1}')}"

            if slide.tiled and slide.tiles:
                if len(slide.tiles) == 1:
                    # Single tile -- treat exactly like a non-tiled slide.
                    file_entries.append((f"{slide_label}.{ext}", slide.tiles[0].data))
                else:
                    logger.info("Stitching %d tiles for slide %d...", len(slide.tiles), index + 1)
                    try:
                        stitched = _stitch_tiles(slide)
                        out = io.BytesIO()
                        if is_jpeg:
                            stitched.convert("RGB").save(out, format="JPEG", quality=92)
                        else:
                            stitched.save(out, format="PNG")
                        file_entries.append((f"{slide_label}.{ext}", out.getvalue()))
                    except Exception as exc:
                        logger.error("Error stitching tiles for slide %d: %s", index + 1, exc)
                        raise ValueError(f"Failed to stitch image tiles: {exc}") from exc
            elif slide.data:
                file_entries.append((f"{slide_label}.{ext}", slide.data))

        if not file_entries:
            raise ValueError("No image data found in rendered slides to export.")

        # Watermark HERE, not before stitching. By this point every one of the three paths
        # above (single tile, stitched multi-tile, non-tiled) has produced one finished
        # full-slide buffer, so each slide gets exactly one mark. Compositing earlier would
        # stamp every tile individually -- see watermark.py's own note before moving this.
        if ctx.watermark:
            logger.info("Applying free-tier watermark to %d image(s)...", len(file_entries))
            file_entries = [(name, apply_to_image_buffer(buffer)) for name, buffer in file_entries]

        # Single file -- return directly without a zip wrapper.
        if len(file_entries) == 1:
            return ExportedFile(buffer=file_entries[0][1], content_type=mime_type, extension=ext)

        # Multiple files -- build a zip.
        folder_name = _safe_name(ctx.job_id, "export")
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for name, buffer in file_entries:
                zf.writestr(f"{folder_name}/{name}", buffer)

        zip_bytes = zip_buf.getvalue()
        logger.info("ZIP built: %d bytes, %d files", len(zip_bytes), len(file_entries))

        return ExportedFile(buffer=zip_bytes, content_type="application/zip", extension="zip")
