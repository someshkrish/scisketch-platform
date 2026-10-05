"""Draws a PDB / mmCIF structure with Mol* in headless Chromium, through the client's /protein-renderer page.

The page (scisketch-client ProteinRendererPage) runs the same Mol* pipeline as the in-app PDB builder, so a protein looks identical here
and in the editor. This service never fetches a structure: Spring downloads it from RCSB (fixed host, size-capped) and sends the text, and
the SSRF guard below stops the page requesting anything but its own origin. WebGL comes from SwiftShader (software), so a render takes a few
seconds and is memory-hungry: concurrent renders are capped.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import re
from typing import Any

from playwright.async_api import async_playwright

from app.config import Settings
from app.schemas.protein import ProteinRenderRequest
from app.services.rendering.playwright_renderer import _CHROMIUM_ARGS, _apply_ssrf_guard, _log_console_message, _log_page_error
from app.services.rendering.url_guard import assert_safe_renderer_url

logger = logging.getLogger("scisketch_platform.rendering.protein")

_DATA_URL_RE = re.compile(r"^data:image/png;base64,(.+)$")
RENDER_TIMEOUT_SECONDS = 150
MAX_CONCURRENT_RENDERS = 2

_slots = asyncio.Semaphore(MAX_CONCURRENT_RENDERS)


class ProteinRenderError(ValueError):
    """The structure could not be drawn (unreadable file, empty structure); mapped to 422 by the router."""


class ProteinRenderer:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def render(self, req: ProteinRenderRequest) -> tuple[bytes, dict[str, Any]]:
        """Returns (png bytes, structure info {atomCount, chainCount, chains})."""
        async with _slots:
            return await asyncio.wait_for(self._render(req), timeout=RENDER_TIMEOUT_SECONDS)

    async def _render(self, req: ProteinRenderRequest) -> tuple[bytes, dict[str, Any]]:
        url = self._settings.protein_renderer_url
        _origin, allowed_host, _port = assert_safe_renderer_url(url)
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, args=_CHROMIUM_ARGS)
            try:
                context = await browser.new_context(viewport={"width": 1300, "height": 1300})
                await _apply_ssrf_guard(context, allowed_host)
                page = await context.new_page()
                page.on("console", _log_console_message)
                page.on("pageerror", _log_page_error)
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                try:
                    await page.wait_for_function("() => !!window.scisketchProtein", timeout=30000)
                except Exception as exc:
                    raise RuntimeError(f"window.scisketchProtein contract missing at {url}") from exc
                try:
                    out = await page.evaluate("async (r) => await window.scisketchProtein.render(r)", req.model_dump())
                except Exception as exc:  # noqa: BLE001 - Mol* throws on unreadable structures; that is the caller's data
                    logger.warning("Protein render failed: %s", str(exc)[:300])
                    raise ProteinRenderError("The structure could not be drawn (is it a valid PDB / mmCIF file?)") from exc
                match = _DATA_URL_RE.match(out.get("dataUrl", ""))
                if not match:
                    raise ProteinRenderError("The renderer returned no image")
                info = out.get("info") or {}
                if not info.get("atomCount"):
                    raise ProteinRenderError("The structure has no atoms to draw")
                return base64.b64decode(match.group(1)), info
            finally:
                try:
                    await browser.close()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Failed to close browser: %s", exc)
