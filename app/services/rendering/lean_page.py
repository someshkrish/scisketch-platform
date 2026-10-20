"""Where the lean export renderer page lives (see LEAN_EXPORT_PLAN.md).

The page is a static file bundled in this image (app/static/lean, built from scisketch-client/src/lean). Chromium opens it straight from
disk, so rendering needs no network and no other service: the translated slides arrive in the request and are drawn by Konva alone.
"""
from __future__ import annotations

from pathlib import Path

LEAN_PAGE_DIR = (Path(__file__).resolve().parents[2] / "static" / "lean").resolve()
LEAN_PAGE_FILE = LEAN_PAGE_DIR / "index.html"
LEAN_BUNDLE_FILE = LEAN_PAGE_DIR / "lean.bundle.js"


def lean_page_url() -> str:
    """file:// URL of the lean renderer page; raises if the bundle was not built."""
    if not LEAN_BUNDLE_FILE.is_file():
        raise RuntimeError(f"The lean renderer bundle is missing at {LEAN_BUNDLE_FILE} (build it with `npm run build:lean` in scisketch-client).")
    return LEAN_PAGE_FILE.as_uri()


def lean_page_prefix() -> str:
    """file:// prefix under which the page may load its own files (and nothing else on disk)."""
    return LEAN_PAGE_DIR.as_uri() + "/"
