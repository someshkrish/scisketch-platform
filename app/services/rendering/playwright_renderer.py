"""Implements RendererPort by driving headless Chromium via Playwright's async API, porting
node-microservice/src/services/playwrightRenderer.js (render_slides/render_pptx_slides) and
the Playwright-capture portion of node-microservice/src/services/thumbnailService.js
(capture_thumbnail).

Ported behavior, preserved exactly:
  - The window.scisketchExport contract calls: loadSketch, renderSlide, waitUntilReady,
    capturePng, captureJpeg, getCanvasInfo, captureTile, capturePptxSlide.
  - The `data:<mime>;base64,<data>` regex parse and its error-message shape.
  - The per-slide 180s timeout in render_slides (render_pptx_slides has NO such timeout in the
    original either -- that asymmetry is preserved, not an oversight introduced here).
  - The maxTilePixels=64_000_000 tiling threshold passed to getCanvasInfo.
  - The "reload the page every 50 tiles" memory-flush workaround, including its off-by-one-
    looking guard (`t > 0 and (t + 1) % 50 == 0 and (t + 1) < total_tiles`) -- for N=101 tiles
    this reloads exactly twice (at tiles 50 and 100), never on the very last tile.
  - render_slides forces PNG (never JPEG) whenever `for_pdf` is set, regardless of
    `pdf_quality`, because JPEG has no alpha channel and a transparent canvas would corrupt.
  - (Deliberate deviation) render_pptx_slides uses `wait_until="domcontentloaded"` like
    render_slides, NOT the original's `networkidle`, which times out on /export-renderer
    (unread 401 bodies from the auth bootstrap keep requests in flight).

SSRF guard applied on ALL THREE rendering paths, including capture_thumbnail. The original
Node source (thumbnailService.js) never applied this guard to thumbnail capture -- a real,
pre-existing gap that was intentionally carried forward during the initial port and flagged
for a human decision. That decision has been made: this service closes the gap rather than
reproducing it, since there is no wire-compat reason to leave thumbnail rendering less safe
than export rendering -- both drive the same renderer URL against the same threat model.

One structural non-behavior difference from the Node source, forced by the RendererPort
contract rather than chosen here: the original writes each captured tile to a temp file on
disk (to trim Node process memory on very large tiled exports) and has pdfExporter/
imageExporter read-then-delete it. RenderedTile.data carries tile bytes directly in memory
instead, since that's what the Protocol's Pydantic models declare -- the temp-file dance was
an internal memory-management detail of the Node worker, not externally observable behavior.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
from typing import Any

from app.config import Settings
from app.interfaces.renderer_port import PptxMediaFile, RenderedSlide, RenderedTile, RenderResult
from app.services.rendering.browser_pool import get_browser_pool
from app.services.rendering.lean_page import lean_page_prefix, lean_page_url
from app.services.rendering.url_guard import assert_safe_renderer_url, is_blocked_request_url

logger = logging.getLogger("scisketch_platform.rendering.playwright")

_DATA_URL_RE = re.compile(r"^data:([^;]+);base64,(.+)$")

_OPAQUE_COLOUR = re.compile(r"^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|rgb\(.*\))$")


def slide_is_opaque(scene_graph: dict[str, Any], slide_id: str) -> bool:
    """Whether the slide's background colour (from the lean payload) is solid. Unknown or transparent counts as not opaque."""
    slides = scene_graph.get("slides") if isinstance(scene_graph, dict) else None
    if not isinstance(slides, list):
        return False
    chosen = next((s for s in slides if isinstance(s, dict) and s.get("id") == slide_id), slides[0] if len(slides) == 1 else None)
    colour = chosen.get("colour") if isinstance(chosen, dict) else None
    return isinstance(colour, str) and bool(_OPAQUE_COLOUR.match(colour.strip()))


class ExportTooLarge(ValueError):
    """The picture asked for would not fit the host's memory budget (MAX_EXPORT_MEGAPIXELS). The message says what would fit."""

# Per-slide render timeout in render_slides (playwrightRenderer.js: "180s max").
SLIDE_TIMEOUT_SECONDS = 180


def dpi_to_pixel_ratio(dpi: float) -> float:
    """Single shared formula: export DPI → devicePixelRatio for canvas captures."""
    return dpi / 96

# The browser itself is shared and launched by browser_pool; each method below leases it, opens its own context + page,
# and closes them when done -- never the browser.



def _decode_data_url(data_url: Any, error_prefix: str) -> tuple[str, bytes]:
    if not data_url or not isinstance(data_url, str):
        raise RuntimeError(f"{error_prefix}: capture returned empty or null dataUrl")

    match = _DATA_URL_RE.match(data_url)
    if not match:
        preview = data_url[:80]
        raise RuntimeError(f'{error_prefix}: dataUrl has unexpected format. Got: "{preview}..."')

    mime = match.group(1)
    buffer = base64.b64decode(match.group(2))
    return mime, buffer


async def _apply_ssrf_guard(context, allowed_host: str) -> None:
    """Installs an SSRF request filter on a browser context: aborts any request to a
    non-HTTP scheme (e.g. file://) or to an internal/metadata host other than the trusted
    renderer host."""

    async def _handler(route):
        url = route.request.url
        if is_blocked_request_url(url, allowed_host):
            logger.warning("[SSRF guard] Blocked request to %s", url)
            await route.abort()
        else:
            await route.continue_()

    await context.route("**/*", _handler)


async def _apply_offline_guard(context) -> None:
    """The lean page needs no network: abort every request except the page's own files (under app/static/lean) and in-page data:/blob: URLs."""
    prefix = lean_page_prefix()

    async def _handler(route):
        url = route.request.url
        if url.startswith(prefix) or url.startswith(("data:", "blob:", "about:")):
            await route.continue_()
        else:
            logger.warning("[offline guard] Blocked request to %s", url[:200])
            await route.abort()

    await context.route("**/*", _handler)


def _log_console_message(msg) -> None:
    try:
        logger.info("[Browser] %s: %s", msg.type, msg.text)
    except Exception:  # noqa: BLE001 - logging must never break rendering
        pass


def _log_page_error(exc: Any) -> None:
    try:
        detail = getattr(exc, "stack", None) or getattr(exc, "message", None) or str(exc)
        logger.error("[Browser Error] %s", detail)
    except Exception:  # noqa: BLE001
        pass


class PlaywrightRenderer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    # ------------------------------------------------------------------
    # measure_slide
    # ------------------------------------------------------------------
    async def measure_slide(self, *, scene_graph: dict[str, Any], slide_id: str) -> dict[str, Any]:
        settings = self._settings
        renderer_url = lean_page_url()

        async with get_browser_pool().lease() as browser:
            try:
                context = await browser.new_context(viewport={"width": 1920, "height": 1080})
                await _apply_offline_guard(context)
                page = await context.new_page()
                page.on("console", _log_console_message)
                page.on("pageerror", _log_page_error)
                await page.goto(renderer_url, wait_until="domcontentloaded", timeout=30000)
                try:
                    await page.wait_for_function("() => !!window.scisketchExport", timeout=15000)
                    await page.wait_for_function("() => !!window.scisketchExport.measureSlide", timeout=15000)
                except Exception as exc:
                    raise RuntimeError(f"window.scisketchExport.measureSlide missing at {renderer_url}") from exc
                await page.evaluate("async (sg) => { await window.scisketchExport.loadSketch(sg); }", scene_graph)
                result = await asyncio.wait_for(
                    page.evaluate(
                        "async (id) => { await window.scisketchExport.renderSlide(id); "
                        "await window.scisketchExport.waitUntilReady(); "
                        "return await window.scisketchExport.measureSlide(); }",
                        slide_id,
                    ),
                    timeout=SLIDE_TIMEOUT_SECONDS,
                )
                if not isinstance(result, dict) or "nodes" not in result:
                    raise ValueError("The slide could not be measured")
                return result
            finally:
                try:
                    await browser.close()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to close browser: %s", exc)

    # ------------------------------------------------------------------
    # render_slides
    # ------------------------------------------------------------------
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
        settings = self._settings
        renderer_url = lean_page_url()

        logger.info("Launching Chromium for export rendering...")

        pixel_ratio = dpi_to_pixel_ratio(dpi)

        img_format_upper = (img_format or "PNG").upper()
        is_jpeg = img_format_upper == "JPEG"
        pdf_quality_override: float | None = None

        # PDF exports: always use PNG for embedding to avoid JPEG corruption from transparent
        # canvas pixels (JPEG does not support transparency).
        if for_pdf:
            is_jpeg = False
            pdf_quality_override = None
        elif pdf_quality and pdf_quality < 1.0:
            # For image exports: forced JPEG if a quality override is provided.
            is_jpeg = True
            pdf_quality_override = pdf_quality

        is_grayscale = color_space == "Grayscale"

        slides: list[RenderedSlide] = []

        async with get_browser_pool().lease() as browser:
            try:
                context = await browser.new_context(viewport={"width": 1920, "height": 1080})
                await _apply_offline_guard(context)
                page = await context.new_page()
                page.on("console", _log_console_message)
                page.on("pageerror", _log_page_error)
                logger.info("Navigating to renderer UI: %s", renderer_url)
                await page.goto(renderer_url, wait_until="domcontentloaded", timeout=30000)

                logger.info("Waiting for frontend contract to mount...")
                try:
                    await page.wait_for_function("() => !!window.scisketchExport", timeout=15000)
                except Exception as exc:
                    raise RuntimeError(
                        f"window.scisketchExport contract missing at {renderer_url}"
                    ) from exc

                logger.info("Loading sceneGraph into frontend renderer...")
                await page.evaluate(
                    "async (sg) => { await window.scisketchExport.loadSketch(sg); }", scene_graph
                )

                for i, slide_id in enumerate(slide_ids):
                    logger.info("Rendering slide %d of %d (%s)...", i + 1, len(slide_ids), slide_id)
                    slide = await asyncio.wait_for(
                        self._render_one_slide(
                            page=page,
                            scene_graph=scene_graph,
                            slide_id=slide_id,
                            pixel_ratio=pixel_ratio,
                            is_jpeg=is_jpeg,
                            pdf_quality_override=pdf_quality_override,
                            is_grayscale=is_grayscale,
                        ),
                        timeout=SLIDE_TIMEOUT_SECONDS,
                    )
                    slides.append(slide)

            except Exception:
                logger.exception("Playwright rendering failed")
                raise
            finally:
                try:
                    await browser.close()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to close browser: %s", exc)

        return RenderResult(slides=slides)

    async def _render_one_slide(
        self,
        *,
        page,
        scene_graph: dict[str, Any],
        slide_id: str,
        pixel_ratio: float,
        is_jpeg: bool,
        pdf_quality_override: float | None,
        is_grayscale: bool,
    ) -> RenderedSlide:
        # 1. Tell the UI to render this slide and wait until ready.
        await page.evaluate(
            "async ({ id }) => { await window.scisketchExport.renderSlide(id); "
            "await window.scisketchExport.waitUntilReady(); }",
            {"id": slide_id},
        )

        canvas_info = await page.evaluate(
            "async ({ pr }) => { return await window.scisketchExport.getCanvasInfo("
            "{ pixelRatio: pr, maxTilePixels: %d }); }" % self._settings.EXPORT_TILE_PIXELS,
            {"pr": pixel_ratio},
        )
        self._check_budget(canvas_info, pixel_ratio)

        needs_tiling = bool(canvas_info.get("needsTiling"))
        tiles_def = canvas_info.get("tiles") or []
        logger.info(
            "Slide %s canvas info: needsTiling=%s, logicalWidth=%s, logicalHeight=%s, tileCount=%d",
            slide_id,
            needs_tiling,
            canvas_info.get("logicalWidth"),
            canvas_info.get("logicalHeight"),
            len(tiles_def),
        )

        if not needs_tiling:
            return await self._capture_non_tiled(
                page=page,
                slide_id=slide_id,
                pixel_ratio=pixel_ratio,
                is_jpeg=is_jpeg,
                pdf_quality_override=pdf_quality_override,
                is_grayscale=is_grayscale,
            )

        return await self._capture_tiled(
            page=page,
            scene_graph=scene_graph,
            slide_id=slide_id,
            pixel_ratio=pixel_ratio,
            is_jpeg=is_jpeg,
            pdf_quality_override=pdf_quality_override,
            is_grayscale=is_grayscale,
            canvas_info=canvas_info,
            tiles_def=tiles_def,
        )

    def _check_budget(self, canvas_info: dict[str, Any], pixel_ratio: float) -> None:
        """Refuse a picture bigger than MAX_EXPORT_MEGAPIXELS before drawing it (a crash would take every other request down with it)."""
        width = float(canvas_info.get("logicalWidth") or 0)
        height = float(canvas_info.get("logicalHeight") or 0)
        limit = self._settings.MAX_EXPORT_MEGAPIXELS * 1_000_000
        pixels = width * height * pixel_ratio * pixel_ratio
        if width > 0 and height > 0 and pixels > limit:
            max_dpi = int((limit / (width * height)) ** 0.5 * 96)
            raise ExportTooLarge(
                f"This slide is {width:.0f} x {height:.0f} px: at {pixel_ratio * 96:.0f} dpi the picture would be {pixels / 1e6:.0f} megapixels, "
                f"over the limit of {self._settings.MAX_EXPORT_MEGAPIXELS:g}. Use at most {max_dpi} dpi for this slide."
            )

    async def _capture_non_tiled(
        self,
        *,
        page,
        slide_id: str,
        pixel_ratio: float,
        is_jpeg: bool,
        pdf_quality_override: float | None,
        is_grayscale: bool,
    ) -> RenderedSlide:
        capture = await page.evaluate(
            """async ({ pr, jpeg, qOverride, gray }) => {
                return jpeg
                  ? await window.scisketchExport.captureJpeg({ pixelRatio: pr, quality: qOverride || 0.92, grayscale: gray })
                  : await window.scisketchExport.capturePng({ pixelRatio: pr, grayscale: gray });
            }""",
            {"pr": pixel_ratio, "jpeg": is_jpeg, "qOverride": pdf_quality_override, "gray": is_grayscale},
        )

        actual_mime, img_buffer = _decode_data_url(capture.get("dataUrl"), f"Slide {slide_id}")

        logger.info("Slide %s: captured %s, buffer size = %d bytes", slide_id, actual_mime, len(img_buffer))

        if len(img_buffer) < 8:
            raise RuntimeError(f"Slide {slide_id}: image buffer is too small ({len(img_buffer)} bytes)")

        actual_is_jpeg = actual_mime in ("image/jpeg", "image/jpg")

        logical_width = capture.get("logicalWidth") or ((capture.get("width") or 0) / pixel_ratio)
        logical_height = capture.get("logicalHeight") or ((capture.get("height") or 0) / pixel_ratio)

        return RenderedSlide(
            slide_id=slide_id,
            title=capture.get("title") or slide_id,
            logical_width=logical_width,
            logical_height=logical_height,
            tiled=False,
            data=img_buffer,
            mime_type=actual_mime,
            is_jpeg=actual_is_jpeg,
        )

    async def _capture_tiled(
        self,
        *,
        page,
        scene_graph: dict[str, Any],
        slide_id: str,
        pixel_ratio: float,
        is_jpeg: bool,
        pdf_quality_override: float | None,
        is_grayscale: bool,
        canvas_info: dict,
        tiles_def: list[dict],
    ) -> RenderedSlide:
        total_tiles = len(tiles_def)
        tiles: list[RenderedTile] = []

        for t, tile_def in enumerate(tiles_def):
            logger.info(
                "Capturing tile %d of %d for slide %s at logical (%s, %s) sizing %sx%s...",
                t + 1,
                total_tiles,
                slide_id,
                tile_def.get("x"),
                tile_def.get("y"),
                tile_def.get("width"),
                tile_def.get("height"),
            )

            tile_capture = await page.evaluate(
                """async ({ tile, pr, jpeg, qOverride, gray }) => {
                    return await window.scisketchExport.captureTile({
                        x: tile.x, y: tile.y, width: tile.width, height: tile.height,
                        pixelRatio: pr, mimeType: jpeg ? 'image/jpeg' : 'image/png',
                        quality: qOverride || 0.92, grayscale: gray
                    });
                }""",
                {
                    "tile": tile_def,
                    "pr": pixel_ratio,
                    "jpeg": is_jpeg,
                    "qOverride": pdf_quality_override,
                    "gray": is_grayscale,
                },
            )

            actual_mime, tile_buffer = _decode_data_url(
                tile_capture.get("dataUrl"), f"Slide {slide_id} Tile {t}"
            )

            logger.info(
                "Slide %s Tile %d: captured %s, buffer size = %d bytes",
                slide_id,
                t,
                actual_mime,
                len(tile_buffer),
            )

            if len(tile_buffer) < 8:
                raise RuntimeError(f"Slide {slide_id} Tile {t}: image buffer is too small ({len(tile_buffer)} bytes)")

            logical_x = tile_capture.get("logicalX")
            logical_y = tile_capture.get("logicalY")
            logical_width = tile_capture.get("logicalWidth")
            logical_height = tile_capture.get("logicalHeight")

            tiles.append(
                RenderedTile(
                    logical_x=logical_x,
                    logical_y=logical_y,
                    logical_width=logical_width,
                    logical_height=logical_height,
                    physical_x=round(logical_x * pixel_ratio),
                    physical_y=round(logical_y * pixel_ratio),
                    mime_type=actual_mime,
                    data=tile_buffer,
                )
            )

            # Brief pause to allow the event loop to process freed strings, then force GC in
            # Chromium to clean up Konva temporary canvases -- mirrors the Node source's
            # setTimeout(100ms) + `window.gc()` pairing exactly.
            await asyncio.sleep(0.1)
            try:
                await page.evaluate("() => { if (window.gc) window.gc(); }")
            except Exception:  # noqa: BLE001 - matches the original's `.catch(() => {})`
                pass

            reload_every = max(1, self._settings.EXPORT_RELOAD_EVERY_TILES)
            if t > 0 and (t + 1) % reload_every == 0 and (t + 1) < total_tiles:
                logger.info("Refreshing page at tile %d to flush Chromium memory...", t + 1)
                await page.reload(wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_function("() => !!window.scisketchExport", timeout=15000)
                await page.evaluate(
                    "async (sg) => { await window.scisketchExport.loadSketch(sg); }", scene_graph
                )
                await page.evaluate(
                    "async ({ id }) => { await window.scisketchExport.renderSlide(id); }", {"id": slide_id}
                )
                await page.evaluate("async () => { await window.scisketchExport.waitUntilReady(); }")

        logical_width = canvas_info.get("logicalWidth")
        logical_height = canvas_info.get("logicalHeight")

        return RenderedSlide(
            slide_id=slide_id,
            title=f"Tiled Slide {slide_id}",
            logical_width=logical_width,
            logical_height=logical_height,
            tiled=True,
            physical_width=round(logical_width * pixel_ratio),
            physical_height=round(logical_height * pixel_ratio),
            tiles=tiles,
            opaque=slide_is_opaque(scene_graph, slide_id),
        )

    # ------------------------------------------------------------------
    # render_pptx_slides
    # ------------------------------------------------------------------
    async def render_pptx_slides(
        self, *, scene_graph: dict[str, Any], slide_ids: list[str], grayscale: bool, dpi: float
    ) -> RenderResult:
        settings = self._settings
        renderer_url = lean_page_url()

        logger.info("Launching Chromium for PPTX XML generation...")

        slides: list[RenderedSlide] = []

        async with get_browser_pool().lease() as browser:
            try:
                context = await browser.new_context(viewport={"width": 1920, "height": 1080})
                await _apply_offline_guard(context)
                page = await context.new_page()
                page.on("console", _log_console_message)
                page.on("pageerror", _log_page_error)

                # `domcontentloaded`, same as render_slides. The Node original used
                # `networkidle`, but that never fires on /export-renderer: the anonymous
                # app bootstrap's GET /auth/v1/me and /auth/v1/preferences 401 and the client
                # throws without reading the body, so Chromium keeps them "in flight" and the
                # goto times out after 30s. The wait_for_function below is the real readiness gate.
                await page.goto(renderer_url, wait_until="domcontentloaded", timeout=30000)

                try:
                    await page.wait_for_function("() => !!window.scisketchExport", timeout=15000)
                except Exception as exc:
                    raise RuntimeError(
                        f"window.scisketchExport contract missing at {renderer_url}"
                    ) from exc

                await page.evaluate(
                    "async (sg) => { await window.scisketchExport.loadSketch(sg); }", scene_graph
                )

                for i, slide_id in enumerate(slide_ids):
                    logger.info("Extracting XML for slide %d of %d...", i + 1, len(slide_ids))

                    slide_data = await page.evaluate(
                        """async ({ id, gray, pr }) => {
                            await window.scisketchExport.renderSlide(id);
                            await window.scisketchExport.waitUntilReady();
                            return await window.scisketchExport.capturePptxSlide({ grayscale: gray, pixelRatio: pr });
                        }""",
                        {"id": slide_id, "gray": grayscale, "pr": dpi_to_pixel_ratio(dpi)},
                    )

                    media_files = [
                        PptxMediaFile(
                            name=m["name"],
                            r_id=m["rId"],
                            data=base64.b64decode(m["bytesAsBase64"]),
                        )
                        for m in slide_data.get("mediaFiles", [])
                    ]

                    slides.append(
                        RenderedSlide(
                            slide_id=slide_id,
                            title=slide_id,
                            # The pptx path never stitches/paginates from these -- the
                            # presentation size is the fixed EMU_W/EMU_H assumed by
                            # pptx_exporter.py, matching the original's own hardcoded 1920x1080
                            # assumption. Populated here only because RenderedSlide requires
                            # them; consistent with the test fixtures' convention.
                            logical_width=1920,
                            logical_height=1080,
                            pptx_xml=slide_data.get("xml"),
                            pptx_media=media_files,
                            pptx_emu_w=slide_data.get("emuW"),
                            pptx_emu_h=slide_data.get("emuH"),
                        )
                    )

            except Exception:
                logger.exception("Playwright PPTX rendering failed")
                raise
            finally:
                try:
                    await browser.close()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to close browser: %s", exc)

        return RenderResult(slides=slides)

    # ------------------------------------------------------------------
    # capture_thumbnail
    # ------------------------------------------------------------------
    async def capture_thumbnail(
        self, *, scene_graph: dict[str, Any], slide_id: str, pixel_ratio: float = 0.25
    ) -> bytes:
        settings = self._settings
        renderer_url = lean_page_url()

        logger.info("Launching Playwright Chromium for slide %s thumbnail render...", slide_id)

        async with get_browser_pool().lease() as browser:
            try:
                context = await browser.new_context(viewport={"width": 1024, "height": 768})
                await _apply_offline_guard(context)
                page = await context.new_page()
                page.on("console", lambda msg: logger.info("[Browser Thumbnail] %s: %s", msg.type, msg.text))
                page.on(
                    "pageerror",
                    lambda exc: logger.error(
                        "[Browser Thumbnail Error] %s", getattr(exc, "message", None) or str(exc)
                    ),
                )

                logger.info("Navigating to renderer UI: %s", renderer_url)
                await page.goto(renderer_url, wait_until="domcontentloaded", timeout=30000)

                await page.wait_for_function("() => !!window.scisketchExport", timeout=15000)

                logger.info("Loading scene graph...")
                await page.evaluate(
                    "async (sg) => { await window.scisketchExport.loadSketch(sg); }", scene_graph
                )

                logger.info("Rendering slide %s...", slide_id)
                await page.evaluate(
                    "async (id) => { await window.scisketchExport.renderSlide(id); "
                    "await window.scisketchExport.waitUntilReady(); }",
                    slide_id,
                )

                logger.info("Capturing PNG screenshot...")
                capture = await page.evaluate(
                    "async (pr) => { return await window.scisketchExport.capturePng({ pixelRatio: pr }); }",
                    pixel_ratio,
                )

                data_url = capture.get("dataUrl")
                if not data_url:
                    raise RuntimeError("capturePng returned empty dataUrl")

                match = _DATA_URL_RE.match(data_url)
                if not match:
                    raise RuntimeError("Invalid base64 dataUrl format returned from capturePng")

                return base64.b64decode(match.group(2))
            finally:
                try:
                    await browser.close()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to close browser in thumbnail capture: %s", exc)
