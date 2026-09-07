"""Tests for watermark.py -- porting watermarkService.js."""
from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas as reportlab_canvas

from app.services.export.watermark import ANGLE_DEG, apply_to_image_buffer, draw_on_pdf_page, PDF_FONT_NAME


def _solid_png(size=(200, 200), rgba=(30, 120, 200, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, rgba).save(buf, format="PNG")
    return buf.getvalue()


def test_apply_to_image_buffer_changes_pixels_but_preserves_dimensions():
    original_bytes = _solid_png()
    watermarked_bytes = apply_to_image_buffer(original_bytes)

    original = Image.open(io.BytesIO(original_bytes)).convert("RGBA")
    watermarked = Image.open(io.BytesIO(watermarked_bytes)).convert("RGBA")

    assert watermarked.size == original.size
    assert watermarked_bytes != original_bytes
    # At least some pixels must differ -- proves the overlay was actually drawn somewhere,
    # not just a lossless re-encode of an unchanged image.
    assert list(original.getdata()) != list(watermarked.getdata())


def test_apply_to_image_buffer_preserves_jpeg_format():
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), (10, 10, 10)).save(buf, format="JPEG")
    original_bytes = buf.getvalue()

    watermarked_bytes = apply_to_image_buffer(original_bytes)
    watermarked = Image.open(io.BytesIO(watermarked_bytes))

    assert watermarked.format == "JPEG"
    assert watermarked.size == (100, 100)


def test_draw_on_pdf_page_runs_without_error_and_draws_content():
    buf = io.BytesIO()
    c = reportlab_canvas.Canvas(buf)
    c.setPageSize((600, 400))

    # Baseline: an empty page's content stream.
    c.showPage()
    c.save()
    empty_len = len(buf.getvalue())

    buf2 = io.BytesIO()
    c2 = reportlab_canvas.Canvas(buf2)
    c2.setPageSize((600, 400))
    draw_on_pdf_page(c2, PDF_FONT_NAME, 600, 400)
    c2.showPage()
    c2.save()
    watermarked_len = len(buf2.getvalue())

    assert watermarked_len > empty_len


def _pillow_rotation_is_clockwise(angle_deg: float) -> bool:
    """Empirically determines whether PIL.Image.rotate(angle_deg) visually rotates a
    rightward-pointing line clockwise (True) or counter-clockwise (False): rotate a thin
    horizontal line and check which way its far end moved in image (y-down) coordinates."""
    size = 101
    cx = cy = size // 2
    img = Image.new("L", (size, size), 0)
    ImageDraw.Draw(img).line([(cx, cy), (cx + 40, cy)], fill=255, width=1)
    rotated = img.rotate(angle_deg, resample=Image.BICUBIC)
    arr = np.array(rotated)
    ys, xs = np.where(arr > 100)
    far = int(np.argmax((xs - cx) ** 2 + (ys - cy) ** 2))
    return bool(ys[far] > cy)  # far end moved DOWN in array coords => visually clockwise


def _reportlab_rotation_is_clockwise(angle_deg: float) -> bool:
    """Empirically determines whether reportlab Canvas.rotate(angle_deg) visually rotates a
    rightward-pointing line clockwise when the PDF page is displayed normally (origin
    bottom-left, y-up): inspect the actual transform matrix reportlab builds and see whether
    a point 40 units along the local +x axis ends up at a lower or higher page-space y."""
    buf = io.BytesIO()
    c = reportlab_canvas.Canvas(buf)
    c.translate(100, 100)
    c.rotate(angle_deg)
    _a, b, _cc, d, _e, f = c._currentMatrix
    y_page = b * 40 + d * 0 + f
    return y_page < 100  # far end has LOWER page-y => appears LOWER when displayed => clockwise


def test_pdf_and_raster_watermarks_rotate_in_the_same_visual_direction():
    """Locks in an invariant this migration must preserve: the PDF watermark
    (draw_on_pdf_page, reportlab) and the PNG/JPEG watermark (apply_to_image_buffer, Pillow)
    must rotate the SAME visual direction as each other for a free-tier export to look
    intentional rather than broken.

    This is exactly the invariant the ORIGINAL pre-migration Node service violated: pdf-lib's
    PDF-space rotation and the SVG-based PNG/JPEG overlay rotated in opposite visual
    directions for the same numeric ANGLE_DEG, because SVG/CSS define a positive rotation
    angle as clockwise while Pillow (like pdf-lib/reportlab's own PDF-space math) defines it
    as counter-clockwise -- the same sign, opposite meaning, depending on the library. This
    test verifies empirically (not by inspection -- see watermark.py's module docstring for
    why that matters) that reportlab and Pillow, as actually used in this file, agree with
    each other, so a future accidental sign change in only one place gets caught here.
    """
    assert _reportlab_rotation_is_clockwise(ANGLE_DEG) == _pillow_rotation_is_clockwise(ANGLE_DEG)
