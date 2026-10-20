"""The lean export renderer (see LEAN_EXPORT_PLAN.md): the static page, its offline request guard, the megapixel budget and opaque-aware stitching."""
import asyncio
import io

import pytest
from PIL import Image

from app.config import Settings
from app.interfaces.renderer_port import RenderedSlide, RenderedTile, RenderResult
from app.interfaces.exporter_port import ExportContext
from app.services.export.image_exporter import ImageExporter
from app.services.rendering import lean_page
from app.services.rendering.browser_pool import BrowserPool
from app.services.rendering.playwright_renderer import ExportTooLarge, PlaywrightRenderer, slide_is_opaque
from app.services.rendering.url_guard import is_blocked_request_url


def test_the_lean_page_and_its_bundle_ship_with_the_service():
    assert lean_page.LEAN_PAGE_FILE.is_file()
    assert lean_page.LEAN_BUNDLE_FILE.stat().st_size > 50_000
    assert lean_page.lean_page_url().startswith("file://") and lean_page.lean_page_url().endswith("/index.html")
    for font in ("Roboto-normal-400.ttf", "Roboto-normal-700.ttf", "Roboto-italic-400.ttf", "Roboto-italic-700.ttf"):
        assert (lean_page.LEAN_PAGE_DIR / "fonts" / font).is_file()


def test_the_request_guard_lets_the_page_load_only_its_own_files():
    prefix = lean_page.lean_page_prefix()
    assert not is_blocked_request_url(prefix + "lean.bundle.js", None, prefix)
    assert not is_blocked_request_url(prefix + "fonts/Roboto-normal-400.ttf", None, prefix)
    assert is_blocked_request_url("file:///etc/passwd", None, prefix)
    assert is_blocked_request_url("file:///etc/passwd", None)  # unchanged default: no file:// at all
    assert not is_blocked_request_url("data:image/png;base64,AAAA", None, prefix)


@pytest.mark.parametrize("colour,opaque", [("#ffffff", True), ("#fff", True), ("rgb(1, 2, 3)", True), ("transparent", False), ("rgba(0,0,0,0.5)", False), ("#ffffff80", False), (None, False)])
def test_a_slide_is_opaque_only_with_a_solid_background(colour, opaque):
    payload = {"lean": 1, "slides": [{"id": "s1", "colour": colour}, {"id": "s2", "colour": "#000"}]}
    assert slide_is_opaque(payload, "s1") is opaque


def test_a_lone_slide_is_used_whatever_id_was_asked_for():
    assert slide_is_opaque({"slides": [{"id": "only", "colour": "#fff"}]}, "something-else") is True
    assert slide_is_opaque({"slides": [{"id": "a", "colour": "#fff"}, {"id": "b", "colour": "#fff"}]}, "something-else") is False
    assert slide_is_opaque({}, "s") is False


def test_the_budget_refuses_a_picture_over_the_limit_and_says_what_would_fit():
    renderer = PlaywrightRenderer(Settings())  # default budget: 21 MP, measured to fit a 512 MB host
    renderer._check_budget({"logicalWidth": 1920, "logicalHeight": 1080}, 300 / 96)  # 20.3 MP: fits
    with pytest.raises(ExportTooLarge) as err:
        renderer._check_budget({"logicalWidth": 1920, "logicalHeight": 1080}, 350 / 96)
    assert "Use at most 305 dpi" in str(err.value)
    renderer._check_budget({"logicalWidth": 960, "logicalHeight": 540}, 600 / 96)  # a deck slide at 600 dpi is only 20 MP


def _png(size, rgba):
    buf = io.BytesIO()
    Image.new("RGBA", size, rgba).save(buf, format="PNG")
    return buf.getvalue()


def _two_tile_slide(opaque, tile_rgba):
    tiles = [RenderedTile(logical_x=0, logical_y=0, logical_width=10, logical_height=10, physical_x=0, physical_y=0, mime_type="image/png", data=_png((10, 10), tile_rgba)),
             RenderedTile(logical_x=10, logical_y=0, logical_width=10, logical_height=10, physical_x=10, physical_y=0, mime_type="image/png", data=_png((10, 10), tile_rgba))]
    return RenderedSlide(slide_id="s", title="S", logical_width=20, logical_height=10, tiled=True, physical_width=20, physical_height=10, tiles=tiles, opaque=opaque)


def test_a_solid_slide_is_stitched_without_an_alpha_channel_and_a_transparent_one_keeps_it():
    ctx = ExportContext(job_id="j", watermark=False, img_format="PNG")
    solid = asyncio.run(ImageExporter().assemble(RenderResult(slides=[_two_tile_slide(True, (10, 20, 30, 255))]), ctx))
    assert Image.open(io.BytesIO(solid.buffer)).mode == "RGB"
    clear = asyncio.run(ImageExporter().assemble(RenderResult(slides=[_two_tile_slide(False, (10, 20, 30, 128))]), ctx))
    out = Image.open(io.BytesIO(clear.buffer)).convert("RGBA")
    assert out.getpixel((5, 5))[3] < 255


def _slide(*children, colour="#FFFFFF", width=200, height=100):
    return {"lean": 1, "slides": [{"id": "s1", "title": "T", "mode": "illustration", "width": width, "height": height, "colour": colour, "defs": {},
            "stage": {"className": "Stage", "attrs": {"width": width, "height": height}, "children": [
                {"className": "Layer", "attrs": {"listening": False}, "children": [{"className": "Rect", "attrs": {"x": 0, "y": 0, "width": width, "height": height, "fill": colour, "name": "canvas-background", "listening": False}}]},
                {"className": "Layer", "attrs": {"listening": False}, "children": list(children)}]}}]}


@pytest.fixture
def real_renderer():
    async def probe():
        pool = BrowserPool()
        await pool.start()  # start and stop in ONE event loop: Playwright objects belong to the loop that made them
        await pool.stop()

    try:
        asyncio.run(probe())
    except Exception as exc:  # noqa: BLE001 - no Chromium installed here
        pytest.skip(f"Chromium unavailable: {exc}")
    return PlaywrightRenderer(Settings())


def test_real_browser_the_platform_draws_a_translated_slide_and_blocks_all_network(real_renderer, monkeypatch):
    from app.services.rendering import browser_pool as bp
    from app.services.rendering.render_service import render_slide_png

    async def run():
        pool = BrowserPool()
        monkeypatch.setattr(bp, "_pool", pool)
        await pool.start()
        try:
            payload = _slide(
                {"className": "Rect", "attrs": {"id": "r1", "x": 20, "y": 10, "width": 60, "height": 40, "fill": "#FF0000"}},
                # a picture from the network must never be fetched: it is simply not drawn
                {"className": "Image", "attrs": {"id": "i1", "x": 100, "y": 10, "width": 50, "height": 50, "url": "http://example.test/x.png"}},
            )
            png = await render_slide_png(renderer=real_renderer, scene_graph=payload, slide_id="s1", dpi=96)
            png2x = await render_slide_png(renderer=real_renderer, scene_graph=payload, slide_id="s1", dpi=192)
            return png, png2x
        finally:
            await pool.stop()

    png, png2x = asyncio.run(run())
    img = Image.open(io.BytesIO(png)).convert("RGB")
    assert img.size == (200, 100)
    assert img.getpixel((50, 30)) == (255, 0, 0)        # the rectangle
    assert img.getpixel((125, 35)) == (255, 255, 255)   # the blocked picture: nothing drawn
    assert Image.open(io.BytesIO(png2x)).size == (400, 200)
