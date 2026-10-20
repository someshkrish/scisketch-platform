"""Shared helpers for the lean-renderer parity harness (see LEAN_EXPORT_PLAN.md).

Golden documents are saved sketches exported from the local dev stack into a folder outside the git repos
(default: <workspace>/tmp/golden). They are never committed.
"""
from __future__ import annotations

import base64
import copy
import glob
import io
import json
import os
from pathlib import Path

from PIL import Image, ImageDraw

WORKSPACE = Path(os.environ.get("SCISKETCH_WORKSPACE", Path(__file__).resolve().parents[3]))
GOLDEN_DIR = Path(os.environ.get("LEAN_GOLDEN_DIR", WORKSPACE / "tmp" / "golden"))
REF_DIR = GOLDEN_DIR / "ref"
LEAN_DIR = GOLDEN_DIR / "lean"
INLINED_DIR = GOLDEN_DIR / "inlined"


def load_docs(kind: str = "slides") -> dict[str, dict]:
    """name -> document, for every non-empty golden document of that kind (slides_*.json / poster_*.json)."""
    docs = {}
    for path in sorted(glob.glob(str(GOLDEN_DIR / f"{kind}_*.json"))):
        doc = json.load(open(path))
        if slides_of(doc):
            docs[Path(path).stem] = doc
    return docs


def slides_of(doc: dict) -> list[dict]:
    """The slides of a saved document; a poster is one document that is itself the single slide."""
    slides = doc.get("layers") or doc.get("slides")
    if slides:
        return slides
    if isinstance(doc.get("sceneGraph"), dict) and doc["sceneGraph"].get("nodes"):
        return [doc]
    return []


def placeholder_png(width: int, height: int, seed: int) -> str:
    """A deterministic picture with a transparent margin, so image sizing, crop and alpha are exercised the same way by both renderers."""
    w, h = max(8, int(width)), max(8, int(height))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    hue = (seed * 53) % 255
    d.rounded_rectangle((w * 0.06, h * 0.06, w * 0.94, h * 0.94), radius=min(w, h) * 0.12, fill=(hue, 120, 255 - hue, 255), outline=(20, 20, 20, 255), width=3)
    d.ellipse((w * 0.25, h * 0.25, w * 0.75, h * 0.75), fill=(255, 255, 255, 230))
    d.line((0, 0, w, h), fill=(255, 0, 0, 255), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def with_inlined_images(doc: dict) -> dict:
    """Stand-in for Spring's ImageInliner: every picture URL becomes a deterministic data URL (same for both renderers)."""
    doc = copy.deepcopy(doc)
    n = 0
    for slide in slides_of(doc):
        if slide.get("backgroundImage") and not str(slide["backgroundImage"]).startswith("data:"):
            slide["backgroundImage"] = placeholder_png(slide.get("width", 960), slide.get("height", 540), 7)
        for node in slide["sceneGraph"]["nodes"].values():
            props = node.get("properties") or {}
            for key in ("url", "iconUrl"):
                value = props.get(key)
                if value and not str(value).startswith("data:") and not str(value).lower().endswith(".svg"):
                    n += 1
                    props[key] = placeholder_png(props.get("width", 64), props.get("height", 64), n)
    return doc


def data_url_to_bytes(data_url: str) -> bytes:
    return base64.b64decode(data_url.split(",", 1)[1])
