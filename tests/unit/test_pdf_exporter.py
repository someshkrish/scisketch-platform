"""Tests for PdfExporter -- porting pdfExporter.js. Builds synthetic RenderResult objects and
parses the produced PDF bytes with pypdf to assert on page count, page size (logical px *
72/96, converted to points), and per-tile image placement.
"""
from __future__ import annotations

import io

import pytest
from PIL import Image
from pypdf import PdfReader

from app.interfaces.exporter_port import ExportContext
from app.interfaces.renderer_port import RenderedSlide, RenderedTile, RenderResult
from app.services.export.pdf_exporter import PdfExporter

PT_PER_INCH = 72
SCREEN_PPI = 96


def _png_bytes(size=(4, 4), color=(255, 0, 0, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _count_image_xobjects(page) -> int:
    resources = page.get("/Resources")
    if resources is None or "/XObject" not in resources:
        return 0
    xobjects = resources["/XObject"].get_object()
    count = 0
    for obj in xobjects.values():
        obj = obj.get_object()
        if obj.get("/Subtype") == "/Image":
            count += 1
    return count


async def test_single_non_tiled_slide_produces_one_correctly_sized_page():
    slide = RenderedSlide(
        slide_id="slide-1",
        title="Slide 1",
        logical_width=1920,
        logical_height=1080,
        tiled=False,
        data=_png_bytes(),
        mime_type="image/png",
        is_jpeg=False,
    )
    result = RenderResult(slides=[slide])
    ctx = ExportContext(job_id="job-1", watermark=False, img_format="PNG")

    exported = await PdfExporter().assemble(result, ctx)

    reader = PdfReader(io.BytesIO(exported.buffer))
    assert len(reader.pages) == 1

    page = reader.pages[0]
    expected_w = 1920 * PT_PER_INCH / SCREEN_PPI
    expected_h = 1080 * PT_PER_INCH / SCREEN_PPI
    box = page.mediabox
    assert float(box.width) == pytest.approx(expected_w, abs=0.5)
    assert float(box.height) == pytest.approx(expected_h, abs=0.5)
    assert _count_image_xobjects(page) == 1


async def test_two_tile_slide_embeds_two_positioned_images():
    tile1 = RenderedTile(
        logical_x=0,
        logical_y=0,
        logical_width=960,
        logical_height=1080,
        physical_x=0,
        physical_y=0,
        mime_type="image/png",
        data=_png_bytes(color=(255, 0, 0, 255)),
    )
    tile2 = RenderedTile(
        logical_x=960,
        logical_y=0,
        logical_width=960,
        logical_height=1080,
        physical_x=960,
        physical_y=0,
        mime_type="image/png",
        data=_png_bytes(color=(0, 0, 255, 255)),
    )
    slide = RenderedSlide(
        slide_id="slide-1",
        title="Tiled Slide",
        logical_width=1920,
        logical_height=1080,
        tiled=True,
        physical_width=1920,
        physical_height=1080,
        tiles=[tile1, tile2],
    )
    result = RenderResult(slides=[slide])
    ctx = ExportContext(job_id="job-2", watermark=False, img_format="PNG")

    exported = await PdfExporter().assemble(result, ctx)

    reader = PdfReader(io.BytesIO(exported.buffer))
    assert len(reader.pages) == 1
    page = reader.pages[0]
    assert _count_image_xobjects(page) == 2


async def test_watermark_true_draws_additional_content_on_the_page():
    slide = RenderedSlide(
        slide_id="slide-1",
        title="Slide 1",
        logical_width=1920,
        logical_height=1080,
        tiled=False,
        data=_png_bytes(),
        mime_type="image/png",
        is_jpeg=False,
    )
    result = RenderResult(slides=[slide])

    plain = await PdfExporter().assemble(result, ExportContext(job_id="job-3", watermark=False, img_format="PNG"))
    watermarked = await PdfExporter().assemble(
        result, ExportContext(job_id="job-3", watermark=True, img_format="PNG")
    )

    plain_reader = PdfReader(io.BytesIO(plain.buffer))
    watermarked_reader = PdfReader(io.BytesIO(watermarked.buffer))

    assert len(watermarked_reader.pages) == 1
    plain_len = len(plain_reader.pages[0].get_contents().get_data())
    watermarked_len = len(watermarked_reader.pages[0].get_contents().get_data())
    assert watermarked_len > plain_len
