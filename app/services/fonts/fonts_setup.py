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


def _font_manager():
    """matplotlib's font manager, imported on first use so that starting the service does not load matplotlib (~30 MB)."""
    from matplotlib import font_manager

    return font_manager

FONTS_DIR = os.path.join(os.path.dirname(__file__), "assets")

FONT_FAMILIES = ["Roboto", "Source Code Pro", "Arimo"]

# Map frontend font name (lowercase) to the name registered in matplotlib.
FONT_MAP = {
    "roboto": "Roboto",
    "source code pro": "Source Code Pro ExtraLight",
    "helvetica": "Arimo",
    "arial": "Arimo",
    "arimo": "Arimo",
}

# The default look for every chart. Figures in Nature, Science, Cell and most journals ask for Arial or Helvetica, and
# GraphPad Prism defaults to Arial. Arimo is the open-source font with Arial's exact metrics (the same letter widths and
# line breaks), so charts look like the journals' figures and can be edited in Illustrator with Arial. It is bundled in
# assets/, so the look does not depend on what the server has installed.
DEFAULT_FAMILY = "Arimo"

# The bundled files are Latin-only subsets (no Greek letters, no >= or <=), so glyphs they lack come from here, in order,
# when the font is installed: Liberation Sans (Arial-metric, full Greek) if the system has it, then DejaVu Sans, which
# matplotlib always ships.
GLYPH_FALLBACKS = ["Liberation Sans", "DejaVu Sans"]

# Families matplotlib resolves itself.
_GENERIC_FAMILIES = {"serif", "monospace", "cursive", "fantasy"}
_DEFAULT_ALIASES = {"", "sans-serif", "sans serif", "sans"}


def register_existing_fonts() -> None:
    """Register all .ttf files in the fonts directory with matplotlib."""
    if not os.path.exists(FONTS_DIR):
        return
    for f in os.listdir(FONTS_DIR):
        if f.endswith(".ttf"):
            path = os.path.join(FONTS_DIR, f)
            try:
                _font_manager().fontManager.addfont(path)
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

            _font_manager().fontManager.addfont(dest_path)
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


def _installed_families() -> set:
    return {f.name for f in _font_manager().fontManager.ttflist}


def resolve_font_family(name=None):
    """The font family (or fallback list) a chart should draw its text with.

    No choice, or the editor's "Sans-serif (default)", gives Arimo (Arial-compatible). A named font gives that font, with
    the same glyph fallbacks, so Greek letters and comparison signs still draw when the chosen font lacks them. A list is
    only ever made of fonts that are installed (asking matplotlib for a missing one logs a warning on every chart).
    """
    key = (name or "").strip().lower()
    if key in _GENERIC_FAMILIES:
        return key
    installed = _installed_families()
    wanted = [DEFAULT_FAMILY] if key in _DEFAULT_ALIASES else [FONT_MAP.get(key, name.strip()), name.strip()]
    stack = []
    for family in wanted + GLYPH_FALLBACKS:
        if family in installed and family not in stack:
            stack.append(family)
    return stack or "sans-serif"


def apply_default_font() -> None:
    """Makes the default family matplotlib's own default, for any text a chart does not give a family explicitly."""
    import matplotlib
    matplotlib.rcParams["font.family"] = resolve_font_family(None)


def setup_fonts() -> None:
    """Registers the bundled fonts and sets the default. Synchronous and offline: call it once at startup."""
    register_existing_fonts()
    apply_default_font()
