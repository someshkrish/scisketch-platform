"""Render the translated golden slides with the LEAN page and compare with the editor's own rendering (capture_reference.py).

    .venv/bin/python tools/lean/compare.py [--only slides_5a30380a] [--ratio 1] [--threshold 24]

For every slide it reports the share of pixels that differ and the largest difference; slides over the tolerance get a diff image in
<golden>/diff/. Exit code 1 when any slide fails (the gate for cutting over to the lean renderer).
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from golden import GOLDEN_DIR, LEAN_DIR, REF_DIR, data_url_to_bytes  # noqa: E402

LEAN_PAGE = Path(__file__).resolve().parents[2] / "app" / "static" / "lean" / "index.html"
DIFF_DIR = GOLDEN_DIR / "diff"


def diff_stats(ref: Image.Image, got: Image.Image, threshold: int) -> tuple[float, int, Image.Image]:
    if ref.size != got.size:
        return 1.0, 255, Image.new("RGB", ref.size, (255, 0, 255))
    d = ImageChops.difference(ref.convert("RGB"), got.convert("RGB"))
    px = d.load()
    w, h = d.size
    bad = 0
    worst = 0
    for y in range(h):
        for x in range(w):
            m = max(px[x, y])
            if m > worst:
                worst = m
            if m > threshold:
                bad += 1
    return bad / (w * h), worst, d.point(lambda v: 255 if v > threshold else 0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--ratio", type=float, default=1.0)
    ap.add_argument("--threshold", type=int, default=24, help="per-channel difference that counts as a changed pixel")
    ap.add_argument("--tolerance", type=float, default=0.002, help="share of changed pixels a slide may have")
    args = ap.parse_args()
    DIFF_DIR.mkdir(parents=True, exist_ok=True)

    failures = 0
    total = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        for path in sorted(LEAN_DIR.glob("*.json")):
            if args.only and args.only not in path.stem:
                continue
            payload = json.loads(path.read_text())
            for index, slide in enumerate(payload["slides"]):
                stem = f"{path.stem}__{index:02d}"
                ref_png = REF_DIR / f"{stem}.png"
                if not ref_png.exists():
                    print(f"{stem}: no reference yet")
                    continue
                page = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(LEAN_PAGE.as_uri())
                try:
                    page.evaluate("async (p) => { await window.scisketchExport.loadSketch(p); }", payload)
                    page.evaluate("async (id) => { await window.scisketchExport.renderSlide(id); await window.scisketchExport.waitUntilReady(); }", slide["id"])
                    data_url = page.evaluate("async (r) => (await window.scisketchExport.capturePng({ pixelRatio: r })).dataUrl", args.ratio)
                except Exception as exc:  # noqa: BLE001
                    print(f"{stem}: LEAN RENDER FAILED: {str(exc)[:160]}")
                    failures += 1
                    total += 1
                    page.context.close()
                    continue
                got = Image.open(io.BytesIO(data_url_to_bytes(data_url)))
                ref = Image.open(ref_png)
                share, worst, mask = diff_stats(ref, got, args.threshold)
                total += 1
                ok = share <= args.tolerance
                if not ok:
                    failures += 1
                    got.save(DIFF_DIR / f"{stem}.lean.png")
                    mask.save(DIFF_DIR / f"{stem}.diff.png")
                print(f"{stem}: {'ok  ' if ok else 'FAIL'} {share * 100:6.3f}% pixels differ (worst channel diff {worst})" + (f"  page errors: {errors[:1]}" if errors else ""))
                page.context.close()
        browser.close()
    print(f"\n{total - failures}/{total} slides within tolerance")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
