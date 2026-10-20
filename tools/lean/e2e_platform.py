"""End to end through the PLATFORM's real code (browser pool, offline guard, tiling, stitching) with the lean page.

    .venv/bin/python tools/lean/e2e_platform.py [--only slides_5a30380a] [--dpi 96]

Renders each translated golden slide through PlaywrightRenderer + the PNG exporter (what POST /internal/slides/render does) and compares
with the editor's own rendering (capture_reference.py) at 96 dpi.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).parent))
from app.config import Settings  # noqa: E402
from app.services.rendering.browser_pool import get_browser_pool  # noqa: E402
from app.services.rendering.playwright_renderer import PlaywrightRenderer  # noqa: E402
from app.services.rendering.render_service import render_slide_png  # noqa: E402
from compare import diff_stats  # noqa: E402
from golden import LEAN_DIR, REF_DIR  # noqa: E402


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--dpi", type=float, default=96)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    pool = get_browser_pool()
    await pool.start()
    renderer = PlaywrightRenderer(Settings())
    bad = total = 0
    try:
        for path in sorted(LEAN_DIR.glob("*.json")):
            if args.only and args.only not in path.stem:
                continue
            payload = json.loads(path.read_text())
            for index, slide in enumerate(payload["slides"]):
                if args.limit and total >= args.limit:
                    break
                stem = f"{path.stem}__{index:02d}"
                started = time.time()
                png = await render_slide_png(renderer=renderer, scene_graph=payload, slide_id=slide["id"], dpi=args.dpi)
                took = time.time() - started
                got = Image.open(io.BytesIO(png))
                total += 1
                if args.dpi == 96 and (REF_DIR / f"{stem}.png").exists():
                    share, worst, _ = diff_stats(Image.open(REF_DIR / f"{stem}.png"), got, 24)
                    ok = share <= 0.002
                    bad += 0 if ok else 1
                    print(f"{stem}: {'ok  ' if ok else 'FAIL'} {share * 100:.3f}% differ, {got.size[0]}x{got.size[1]} in {took:.1f}s")
                else:
                    print(f"{stem}: {got.size[0]}x{got.size[1]} in {took:.1f}s")
    finally:
        await pool.stop()
    print(f"\n{total - bad}/{total} through the platform OK")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
