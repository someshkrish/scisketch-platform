"""Tests for ImageExporter's tile-stitching -- porting imageExporter.js's sharp-based stitch
step. Uses two semi-transparent tiles over an opaque white canvas specifically so that a
naive `Image.paste(src, (x, y))` (no mask) -- which overwrites destination pixels including
alpha, instead of alpha-compositing -- would leave a visibly different (wrong) result than the
mask-based paste this module uses.
"""
from __future__ import annotations

import io

from PIL import Image

from app.interfaces.exporter_port import ExportContext
from app.interfaces.renderer_port import RenderedSlide, RenderedTile, RenderResult
from app.services.export.image_exporter import ImageExporter

TILE_A_RGBA = (200, 50, 50, 128)  # semi-transparent red
TILE_B_RGBA = (50, 50, 200, 128)  # semi-transparent blue


def _solid_png(size, rgba) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, rgba).save(buf, format="PNG")
    return buf.getvalue()


def _expected_pixel_via_masked_paste(base_rgba, fg_rgba) -> tuple:
    """Computes the same masked-paste blend the implementation performs, on a 1x1 canvas, so
    the test doesn't have to hand-derive Pillow's exact blend arithmetic."""
    base = Image.new("RGBA", (1, 1), base_rgba)
    fg = Image.new("RGBA", (1, 1), fg_rgba)
    base.paste(fg, (0, 0), fg)
    return base.getpixel((0, 0))


async def test_two_tiles_stitch_to_correct_alpha_blended_positions():
    tile_a = RenderedTile(
        logical_x=0,
        logical_y=0,
        logical_width=10,
        logical_height=10,
        physical_x=0,
        physical_y=0,
        mime_type="image/png",
        data=_solid_png((10, 10), TILE_A_RGBA),
    )
    tile_b = RenderedTile(
        logical_x=10,
        logical_y=0,
        logical_width=10,
        logical_height=10,
        physical_x=10,
        physical_y=0,
        mime_type="image/png",
        data=_solid_png((10, 10), TILE_B_RGBA),
    )
    slide = RenderedSlide(
        slide_id="slide-1",
        title="Tiled Slide",
        logical_width=20,
        logical_height=10,
        tiled=True,
        physical_width=20,
        physical_height=10,
        tiles=[tile_a, tile_b],
    )
    result = RenderResult(slides=[slide])
    ctx = ExportContext(job_id="job-1", watermark=False, img_format="PNG")

    exported = await ImageExporter().assemble(result, ctx)

    stitched = Image.open(io.BytesIO(exported.buffer)).convert("RGBA")
    assert stitched.size == (20, 10)

    white_opaque = (255, 255, 255, 255)
    expected_a = _expected_pixel_via_masked_paste(white_opaque, TILE_A_RGBA)
    expected_b = _expected_pixel_via_masked_paste(white_opaque, TILE_B_RGBA)

    # A point well inside tile A's region (physical x in [0,10)).
    assert stitched.getpixel((5, 5)) == expected_a
    # A point well inside tile B's region (physical x in [10,20)).
    assert stitched.getpixel((15, 5)) == expected_b

    # Prove real alpha compositing happened, not a naive overwrite: a bare
    # `paste(src, (x, y))` without a mask would leave the raw, un-blended tile RGBA in place
    # (alpha=128 verbatim) rather than blending it over the opaque white background.
    assert stitched.getpixel((5, 5)) != TILE_A_RGBA
    assert stitched.getpixel((15, 5)) != TILE_B_RGBA
    # The masked blend should be fully opaque-looking (much higher alpha than the raw tile's
    # 128) since it's composited over an opaque background.
    assert stitched.getpixel((5, 5))[3] > TILE_A_RGBA[3]
    assert stitched.getpixel((15, 5))[3] > TILE_B_RGBA[3]


async def test_single_tile_slide_passes_through_without_stitching():
    tile = RenderedTile(
        logical_x=0,
        logical_y=0,
        logical_width=10,
        logical_height=10,
        physical_x=0,
        physical_y=0,
        mime_type="image/png",
        data=_solid_png((10, 10), (1, 2, 3, 255)),
    )
    slide = RenderedSlide(
        slide_id="slide-1",
        title="Single Tile Slide",
        logical_width=10,
        logical_height=10,
        tiled=True,
        physical_width=10,
        physical_height=10,
        tiles=[tile],
    )
    result = RenderResult(slides=[slide])
    ctx = ExportContext(job_id="job-2", watermark=False, img_format="PNG")

    exported = await ImageExporter().assemble(result, ctx)

    # Single tile -> raw bytes passed straight through, byte-identical to the tile's own PNG.
    assert exported.buffer == tile.data
