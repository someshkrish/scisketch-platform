"""Port of node-microservice/src/services/watermarkService.js.

Phase 4d — free-tier export watermarking.

READ THIS BEFORE "SIMPLIFYING" THE TWO CALL SITES INTO ONE.
The obvious refactor is to composite a watermark once, right after the renderer produces its
slides. That is wrong twice over:

  1. Slides TILE above maxTilePixels (64M). The renderer returns a RenderedSlide with
     `tiled=True, tiles=[...]` rather than one buffer, so compositing there would stamp the
     mark on EVERY TILE. Tiling is not an edge case here — it is exactly what a large canvas
     at high DPI does, i.e. precisely the exports a paid tier cares about.
  2. PDF never stitches at all. `pdf_exporter` embeds each tile separately at its own logical
     coordinates, so for PDF there is no full-slide buffer in existence to composite onto.

Hence two format-appropriate implementations instead:
  - PDF  -> draw_on_pdf_page(): a vector overlay drawn once per PAGE, after the images are
            placed. Tile-agnostic, sharper at any zoom, and far smaller than rasterising.
  - PNG  -> apply_to_image_buffer(): a Pillow raster composite onto the already STITCHED
            buffer, in image_exporter, never per tile.

PPTX is deliberately absent: it is editable OOXML with no raster to stamp, and the product
decision (Salt, 2026-08-20) is to gate the format as a paid feature rather than hand-inject a
shape into each slide's XML.

Pillow has no SVG rasterizer, so `apply_to_image_buffer` cannot be a literal port of the
original's SVG-string-overlay (`buildOverlaySvg` in the JS source) — it rebuilds the same
rotated repeating-text grid using PIL.ImageDraw/PIL.ImageFont on a transparent RGBA overlay
instead. This is NOT pixel-identical to the original SVG-based overlay; that is an accepted,
flagged visual-parity risk (see the migration plan), not a silent behavior change.

ROTATION DIRECTION — verified, not assumed (see test_pdf_and_raster_watermarks_rotate_in_
the_same_visual_direction in tests/unit/test_watermark.py for the empirical check this
comment summarizes): the pre-migration Node service's two watermarks visually rotated in
OPPOSITE directions from each other for the same ANGLE_DEG=-30 constant — pdf-lib's PDF-space
rotation (y-up, standard math convention: positive=CCW) is visually clockwise for -30,
while the SVG-based PNG/JPEG overlay (SVG/CSS explicitly define positive-angle-rotate as
CLOCKWISE, the opposite label convention) is visually counter-clockwise for the same -30.
That was a real, pre-existing inconsistency in the original service. In THIS port, reportlab's
`Canvas.rotate()` uses the same PDF-space math convention as pdf-lib (verified via its
transform matrix — no library discretion here, it's dictated by the PDF spec's coordinate
space), so the PDF path is still visually clockwise, unchanged. Pillow's `Image.rotate()`
documents its positive angle as counter-clockwise "as viewed" (i.e. the opposite label
convention from SVG, despite both being y-down pixel grids) — which means `apply_to_image_
buffer`'s rotation ended up visually CLOCKWISE for -30, i.e. it now matches the PDF path,
not the original SVG path. Net effect: the two paths in THIS service already rotate the same
visual direction as each other — the old cross-format inconsistency was resolved as a side
effect of Pillow's and reportlab's respective angle-sign conventions, not by a deliberate
sign flip. Do not "helpfully" flip either ANGLE_DEG usage without re-running the empirical
test above; the sign math here is genuinely non-obvious and has already been gotten wrong
once (in an earlier analysis of this exact file, before this comment was written).
"""
from __future__ import annotations

import logging
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger("scisketch_platform.export.watermark")

WATERMARK_TEXT = "SciSketch — Free plan"

# Kept low enough to leave the figure readable, high enough to be obvious in a screenshot.
# Tuned (in the original) against both a 1500x1050 and a 6000x4200 export.
IMAGE_OPACITY = 0.14
PDF_OPACITY = 0.12

# A fixed grid rather than a fixed pixel step, so the element count stays bounded regardless
# of export size (a 6000x4200 page and a 1500x1050 one both get the same number of marks,
# just scaled).
COLS = 4
ROWS = 6
ANGLE_DEG = -30

# reportlab's standard (non-embedded) Helvetica — the equivalent of the original's
# `PDF_FONT: StandardFonts.Helvetica`. reportlab's 14 standard fonts need no explicit
# embedding step (unlike pdf-lib's `embedFont`), so this is just a font *name* passed to
# `canvas.setFont`.
PDF_FONT_NAME = "Helvetica"

_FONT_CANDIDATES = (
    "Helvetica.ttf",
    "Arial.ttf",
    "DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _load_watermark_font(size: int) -> ImageFont.ImageFont:
    """Best-effort truetype font lookup across platforms, falling back to Pillow's bundled
    default bitmap font when nothing scalable is available. Exact glyph shape is not a
    correctness requirement here — see this module's docstring."""
    for name in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        # Older Pillow: load_default() takes no size argument.
        return ImageFont.load_default()


def draw_on_pdf_page(page, font: str, page_width: float, page_height: float) -> None:
    """Draws the watermark onto one PDF page as vector text, after its images are placed.

    Tile-agnostic by construction: it draws on the page, not on any particular embedded
    image. `page` is the reportlab `Canvas` positioned on the page to draw onto (reportlab has
    no separate per-page object the way pdf-lib does — the Canvas itself is the drawing
    surface for "the current page"). `font` is a reportlab font name (see PDF_FONT_NAME).

    Direct port of watermarkService.js's drawOnPdfPage, translated to reportlab's
    save/translate/rotate/restore idiom in place of pdf-lib's single `drawText(..., {rotate})`
    call — both operate in the same PDF coordinate space (origin bottom-left, y-up, positive
    rotation angles counterclockwise), so ANGLE_DEG needs no sign adjustment here.
    """
    font_size = max(10, round(page_width / 34))
    step_x = page_width / COLS
    step_y = page_height / ROWS

    page.saveState()
    try:
        page.setFont(font, font_size)
        page.setFillColorRGB(0, 0, 0)
        page.setFillAlpha(PDF_OPACITY)

        for row in range(-1, ROWS + 2):
            for col in range(-1, COLS + 2):
                x = col * step_x
                y = row * step_y
                page.saveState()
                try:
                    page.translate(x, y)
                    page.rotate(ANGLE_DEG)
                    page.drawString(0, 0, WATERMARK_TEXT)
                finally:
                    page.restoreState()
    finally:
        page.restoreState()


def _build_overlay(width: int, height: int) -> Image.Image:
    """Rebuilds watermarkService.js's rotated repeating-text SVG grid (`buildOverlaySvg`) as a
    Pillow RGBA overlay the same size as the target image."""
    font_size = max(14, round(width / 34))
    step_x = width / COLS
    step_y = height / ROWS

    font = _load_watermark_font(font_size)
    alpha = max(0, min(255, round(IMAGE_OPACITY * 255)))
    fill = (0, 0, 0, alpha)

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    # Render one mark onto its own padded tile, rotate that tile, then paste (alpha-blended,
    # via its own alpha channel as mask) at each grid position — Pillow has no "rotate text
    # about an arbitrary point in place" primitive, so a per-mark tile + rotate + paste stands
    # in for the SVG `transform="rotate(angle x y)"` on each <text>.
    probe = ImageDraw.Draw(overlay)
    bbox = probe.textbbox((0, 0), WATERMARK_TEXT, font=font)
    text_w = max(1, bbox[2] - bbox[0])
    text_h = max(1, bbox[3] - bbox[1])
    pad = max(text_w, text_h)  # generous padding so rotation doesn't clip the glyphs

    tile = Image.new("RGBA", (text_w + pad * 2, text_h + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((pad - bbox[0], pad - bbox[1]), WATERMARK_TEXT, font=font, fill=fill)
    rotated = tile.rotate(ANGLE_DEG, expand=True, resample=Image.BICUBIC)
    rw, rh = rotated.size

    # Start one step outside the canvas on each axis so the rotated text still covers the
    # corners rather than leaving them bare — same loop bounds as the original.
    for row in range(-1, ROWS + 2):
        for col in range(-1, COLS + 2):
            x = round(col * step_x)
            y = round(row * step_y)
            overlay.paste(rotated, (x - rw // 2, y - rh // 2), rotated)

    return overlay


def apply_to_image_buffer(buffer: bytes) -> bytes:
    """Composites the watermark onto a finished raster buffer.

    MUST be called on a stitched, full-slide image — see the module docstring.
    """
    try:
        image = Image.open(BytesIO(buffer))
        image.load()
    except Exception:
        logger.warning("[watermark] could not read image dimensions; returning original buffer")
        return buffer

    width, height = image.size
    if not width or not height:
        logger.warning("[watermark] could not read image dimensions; returning original buffer")
        return buffer

    fmt = (image.format or "PNG").upper()
    base = image.convert("RGBA")
    overlay = _build_overlay(width, height)
    composited = Image.alpha_composite(base, overlay)

    out = BytesIO()
    if fmt == "JPEG":
        composited.convert("RGB").save(out, format="JPEG", quality=92)
    else:
        composited.save(out, format="PNG")
    return out.getvalue()
