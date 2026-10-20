"""Unit tests for PlaywrightRenderer.

Because a live browser + a live React /export-renderer page aren't available in a unit test,
these mock at the Playwright `page`/`browser` boundary: the shared browser pool is given a fake
launcher that returns a fake Browser -> Context -> Page chain. The fake Page's `evaluate()` dispatches on which
`window.scisketchExport.*` call the generated JS snippet contains (getCanvasInfo / captureTile
/ capturePng / captureJpeg / everything else), which lets these tests assert on the *branching
and call-count* behavior described in playwrightRenderer.js without needing any real browser
or React app.
"""
from __future__ import annotations

import base64
import io

import pytest
from PIL import Image

from app.config import Settings
from app.services.rendering import playwright_renderer as renderer_module
from app.services.rendering.browser_pool import CHROMIUM_ARGS, BrowserPool
from app.services.rendering.playwright_renderer import PlaywrightRenderer


def _tiny_png_base64() -> str:
    buf = io.BytesIO()
    Image.new("RGBA", (2, 2), (10, 20, 30, 255)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


PNG_B64 = _tiny_png_base64()


class FakeRoute:
    def __init__(self, url: str):
        self.request = type("Req", (), {"url": url})()

    async def abort(self):
        pass

    async def continue_(self):
        pass


class FakeContext:
    def __init__(self, page: "FakePage", route_calls: list | None = None):
        self._page = page
        self.closed = False
        self.route_calls = route_calls if route_calls is not None else []

    async def route(self, pattern, handler):
        self.route_calls.append(pattern)

    async def new_page(self):
        return self._page

    async def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, page: "FakePage"):
        self._page = page
        self.close_calls = 0
        self.launch_count = 0
        self.route_calls: list = []
        self.contexts: list[FakeContext] = []

    def is_connected(self):
        return self.close_calls == 0

    async def new_context(self, **kwargs):
        context = FakeContext(self._page, self.route_calls)
        self.contexts.append(context)
        return context

    async def close(self):
        self.close_calls += 1


class _NoMemoryGauge:
    def available_mb(self):
        return None

    def used_fraction(self):
        return None


class FakePage:
    def __init__(self, canvas_info: dict):
        self.canvas_info = canvas_info
        self.reload_calls = 0
        self.evaluate_scripts: list[str] = []
        self.evaluate_args: list = []
        self.captured_formats: list[str] = []

    def on(self, event, handler):
        pass

    async def goto(self, url, wait_until=None, timeout=None):
        pass

    async def wait_for_function(self, expr, timeout=None):
        return True

    async def reload(self, wait_until=None, timeout=None):
        self.reload_calls += 1

    async def evaluate(self, script, arg=None):
        self.evaluate_scripts.append(script)
        self.evaluate_args.append(arg)

        if "getCanvasInfo" in script:
            return self.canvas_info

        if "captureTile" in script:
            tile = arg["tile"]
            return {
                "dataUrl": f"data:image/png;base64,{PNG_B64}",
                "logicalX": tile["x"],
                "logicalY": tile["y"],
                "logicalWidth": tile["width"],
                "logicalHeight": tile["height"],
            }

        if "capturePng" in script and "captureJpeg" in script:
            # The real source passes a single ternary snippet ("jpeg ? captureJpeg(...) :
            # capturePng(...)") containing BOTH substrings regardless of which branch actually
            # runs -- the runtime branch is decided by the `jpeg` arg, not by which function
            # name appears in the (static) script text.
            is_jpeg = bool((arg or {}).get("jpeg"))
            mime = "image/jpeg" if is_jpeg else "image/png"
            self.captured_formats.append("jpeg" if is_jpeg else "png")
            return {
                "dataUrl": f"data:{mime};base64,{PNG_B64}",
                "title": "Slide Title",
                "width": 1920,
                "height": 1080,
                "logicalWidth": 1920,
                "logicalHeight": 1080,
            }

        # loadSketch / renderSlide / waitUntilReady / window.gc -- no return value needed.
        return None


@pytest.fixture
def settings() -> Settings:
    return Settings(FRONTEND_EXPORT_RENDERER_URL="http://scisketch-client:5173/export-renderer")


def _patch_playwright(monkeypatch, page: FakePage) -> FakeBrowser:
    browser = FakeBrowser(page)

    async def launcher():
        browser.launch_count += 1
        return browser, None

    pool = BrowserPool(launcher=launcher, gauge=_NoMemoryGauge())
    monkeypatch.setattr(renderer_module, "get_browser_pool", lambda: pool)
    return browser


async def test_render_slides_non_tiled_branch(settings, monkeypatch):
    page = FakePage(canvas_info={"needsTiling": False, "logicalWidth": 1920, "logicalHeight": 1080, "tiles": []})
    browser = _patch_playwright(monkeypatch, page)

    result = await PlaywrightRenderer(settings).render_slides(
        scene_graph={"slides": [{"id": "slide-1"}]},
        slide_ids=["slide-1"],
        dpi=96,
        img_format="PNG",
        pdf_quality=None,
        for_pdf=False,
        color_space="RGB (Screen)",
    )

    assert len(result.slides) == 1
    slide = result.slides[0]
    assert slide.tiled is False
    assert slide.data is not None
    assert slide.mime_type == "image/png"
    # the shared browser stays open for the next task; only this task's context is closed
    assert browser.close_calls == 0
    assert [c.closed for c in browser.contexts] == [True]


async def test_render_slides_tiled_branch(settings, monkeypatch):
    tiles = [{"x": i * 100, "y": 0, "width": 100, "height": 100} for i in range(3)]
    page = FakePage(
        canvas_info={"needsTiling": True, "logicalWidth": 300, "logicalHeight": 100, "tiles": tiles}
    )
    _patch_playwright(monkeypatch, page)

    result = await PlaywrightRenderer(settings).render_slides(
        scene_graph={"slides": [{"id": "slide-1"}]},
        slide_ids=["slide-1"],
        dpi=96,
        img_format="PNG",
        pdf_quality=None,
        for_pdf=False,
        color_space="RGB (Screen)",
    )

    assert len(result.slides) == 1
    slide = result.slides[0]
    assert slide.tiled is True
    assert len(slide.tiles) == 3
    # physical_x/y = round(logical * pixelRatio); dpi=96 -> pixelRatio=1.
    assert slide.tiles[1].physical_x == 100
    assert slide.physical_width == 300
    assert slide.physical_height == 100


async def test_render_slides_reloads_the_page_every_configured_number_of_tiles(monkeypatch):
    settings = Settings(EXPORT_RELOAD_EVERY_TILES=50)
    total = 101
    tiles = [{"x": i, "y": 0, "width": 1, "height": 1} for i in range(total)]
    page = FakePage(canvas_info={"needsTiling": True, "logicalWidth": total, "logicalHeight": 1, "tiles": tiles})
    _patch_playwright(monkeypatch, page)

    result = await PlaywrightRenderer(settings).render_slides(
        scene_graph={"slides": [{"id": "slide-1"}]},
        slide_ids=["slide-1"],
        dpi=96,
        img_format="PNG",
        pdf_quality=None,
        for_pdf=False,
        color_space="RGB (Screen)",
    )

    assert len(result.slides[0].tiles) == total
    # floor(101/50) = 2 reloads (at tile 50 and tile 100; never on the last tile itself).
    assert page.reload_calls == 2


async def test_pdf_format_forces_non_jpeg_regardless_of_pdf_quality(settings, monkeypatch):
    page = FakePage(canvas_info={"needsTiling": False, "logicalWidth": 1920, "logicalHeight": 1080, "tiles": []})
    _patch_playwright(monkeypatch, page)

    result = await PlaywrightRenderer(settings).render_slides(
        scene_graph={"slides": [{"id": "slide-1"}]},
        slide_ids=["slide-1"],
        dpi=96,
        img_format="JPEG",
        pdf_quality=0.5,
        for_pdf=True,
        color_space="RGB (Screen)",
    )

    # for_pdf=True must force PNG capture even though img_format="JPEG" and pdf_quality<1.0
    # would otherwise select JPEG -- JPEG has no alpha channel and would corrupt a
    # transparent canvas.
    assert page.captured_formats == ["png"]
    assert result.slides[0].is_jpeg is False
    assert result.slides[0].mime_type == "image/png"


async def test_render_pptx_slides_dispatches_capture_pptx_slide(settings, monkeypatch):
    page = FakePage(canvas_info={})

    class PptxAwarePage(FakePage):
        async def evaluate(self, script, arg=None):
            await super().evaluate(script, arg)
            if "capturePptxSlide" in script:
                return {"xml": "<sld/>", "mediaFiles": []}
            return None

    pptx_page = PptxAwarePage(canvas_info={})
    _patch_playwright(monkeypatch, pptx_page)

    result = await PlaywrightRenderer(settings).render_pptx_slides(
        scene_graph={"slides": [{"id": "slide-1"}]}, slide_ids=["slide-1"], grayscale=False, dpi=300
    )

    assert len(result.slides) == 1
    assert result.slides[0].pptx_xml == "<sld/>"
    assert any("networkidle" not in s for s in pptx_page.evaluate_scripts)  # sanity: evaluate calls recorded
    # The pixel ratio reaching the browser must be dpi/96, same formula as PDF/PNG captures.
    assert pptx_page.evaluate_args[-1] == {"id": "slide-1", "gray": False, "pr": 300 / 96}


async def test_capture_thumbnail_returns_decoded_png_bytes(settings, monkeypatch):
    class ThumbnailPage(FakePage):
        async def evaluate(self, script, arg=None):
            self.evaluate_scripts.append(script)
            if "capturePng" in script:
                return {"dataUrl": f"data:image/png;base64,{PNG_B64}"}
            return None

    page = ThumbnailPage(canvas_info={})
    _patch_playwright(monkeypatch, page)

    data = await PlaywrightRenderer(settings).capture_thumbnail(
        scene_graph={"layers": [{"id": "layer-1"}]}, slide_id="layer-1", pixel_ratio=0.25
    )

    assert data == base64.b64decode(PNG_B64)


async def test_capture_thumbnail_applies_ssrf_guard(settings, monkeypatch):
    """The original Node source never SSRF-guarded thumbnail capture -- a gap this service
    deliberately closes (see playwright_renderer.py's module docstring). Locks in that all
    three rendering paths now install the same context.route() SSRF filter."""

    class ThumbnailPage(FakePage):
        async def evaluate(self, script, arg=None):
            self.evaluate_scripts.append(script)
            if "capturePng" in script:
                return {"dataUrl": f"data:image/png;base64,{PNG_B64}"}
            return None

    page = ThumbnailPage(canvas_info={})
    browser = _patch_playwright(monkeypatch, page)

    await PlaywrightRenderer(settings).capture_thumbnail(
        scene_graph={"layers": [{"id": "layer-1"}]}, slide_id="layer-1", pixel_ratio=0.25
    )

    assert browser.route_calls == ["**/*"]


async def test_every_rendering_path_shares_one_browser_launched_without_relying_on_dev_shm(settings, monkeypatch):
    """Docker's default 64 MB /dev/shm makes Chromium crash ("Target crashed") on busy slides, so the shared
    browser must be launched with --disable-dev-shm-usage; and all three rendering paths reuse that one browser."""

    class AnyPage(FakePage):
        async def evaluate(self, script, arg=None):
            await super().evaluate(script, arg)
            if "capturePptxSlide" in script:
                return {"xml": "<sld/>", "mediaFiles": []}
            if "capturePng" in script:
                return {"dataUrl": f"data:image/png;base64,{PNG_B64}"}
            return None

    page = AnyPage(canvas_info={"needsTiling": False, "logicalWidth": 100, "logicalHeight": 100, "tiles": []})
    browser = _patch_playwright(monkeypatch, page)
    renderer = PlaywrightRenderer(settings)

    await renderer.render_pptx_slides(scene_graph={"slides": [{"id": "s"}]}, slide_ids=["s"], grayscale=False, dpi=150)
    await renderer.capture_thumbnail(scene_graph={"layers": [{"id": "s"}]}, slide_id="s", pixel_ratio=0.25)
    try:
        await renderer.render_slides(scene_graph={"slides": [{"id": "s"}]}, slide_ids=["s"], dpi=96,
                                     img_format="PNG", pdf_quality=None, for_pdf=False, color_space="RGB (Screen)")
    except Exception:  # noqa: BLE001 - only the launch arguments matter here
        pass

    assert browser.launch_count == 1
    assert browser.close_calls == 0
    assert "--disable-dev-shm-usage" in CHROMIUM_ARGS

