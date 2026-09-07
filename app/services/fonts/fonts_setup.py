"""Port of scisketch-utils/app/fonts_setup.py.

Registers the bundled TTF assets with matplotlib on startup, then tries to download any
missing weights/styles from Google Fonts in a background thread — never blocking startup,
matching the original's fire-and-forget behavior exactly (network failures are swallowed).
"""
from __future__ import annotations

import os
import re
import threading
import urllib.parse

import requests
from matplotlib import font_manager

FONTS_DIR = os.path.join(os.path.dirname(__file__), "assets")

FONT_FAMILIES = ["Roboto", "Source Code Pro", "Arimo"]

# Map frontend font name (lowercase) to the name registered in matplotlib.
FONT_MAP = {
    "roboto": "Roboto",
    "source code pro": "Source Code Pro ExtraLight",
    "helvetica": "Arimo",
}


def register_existing_fonts() -> None:
    """Register all .ttf files in the fonts directory with matplotlib."""
    if not os.path.exists(FONTS_DIR):
        return
    for f in os.listdir(FONTS_DIR):
        if f.endswith(".ttf"):
            path = os.path.join(FONTS_DIR, f)
            try:
                font_manager.fontManager.addfont(path)
            except Exception:
                pass


def download_and_register_google_font(font_family: str) -> None:
    """Download the TTF files for a given font family from Google Fonts and register them."""
    os.makedirs(FONTS_DIR, exist_ok=True)
    url = f"https://fonts.googleapis.com/css?family={urllib.parse.quote(font_family)}:400,400i,700,700i"
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        css = r.text

        blocks = css.split("@font-face")
        for block in blocks:
            if "font-family" not in block:
                continue

            style_match = re.search(r"font-style:\s*([^;]+);", block)
            style = style_match.group(1).strip() if style_match else "normal"

            weight_match = re.search(r"font-weight:\s*([^;]+);", block)
            weight = weight_match.group(1).strip() if weight_match else "400"

            url_match = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.ttf)\)", block)
            if not url_match:
                continue
            font_url = url_match.group(1).strip()

            filename = f"{font_family.replace(' ', '')}-{style}-{weight}.ttf"
            dest_path = os.path.join(FONTS_DIR, filename)

            if not os.path.exists(dest_path):
                font_r = requests.get(font_url, timeout=15)
                font_r.raise_for_status()
                with open(dest_path, "wb") as f:
                    f.write(font_r.content)

            font_manager.fontManager.addfont(dest_path)
    except Exception:
        # Gracefully handle network errors or parsing issues.
        pass


def setup_fonts_async() -> None:
    """Initializes and registers all custom fonts asynchronously."""
    register_existing_fonts()

    def _worker() -> None:
        for family in FONT_FAMILIES:
            download_and_register_google_font(family)

    threading.Thread(target=_worker, daemon=True).start()
