"""Capture the EDITOR's rendering of every golden slide: PNG, Konva stage JSON and lint measurement.

    .venv/bin/python tools/lean/capture_reference.py [--url http://localhost:3000/export-renderer] [--ratio 1] [--only slides_0c51eaa8]

This is the oracle the lean renderer is compared against (pixel diff, structural diff, measurement diff).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from golden import REF_DIR, data_url_to_bytes, load_docs, slides_of, with_inlined_images  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:3000/export-renderer")
    ap.add_argument("--ratio", type=float, default=1.0)
    ap.add_argument("--only", default=None, help="only documents whose name contains this")
    ap.add_argument("--kind", default="slides")
    args = ap.parse_args()
    REF_DIR.mkdir(parents=True, exist_ok=True)

    docs = {k: v for k, v in load_docs(args.kind).items() if not args.only or args.only in k}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        for name, raw in docs.items():
            doc = with_inlined_images(raw)
            for index, slide in enumerate(slides_of(doc)):
                page = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
                errors: list[str] = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("console", lambda m: errors.append("console: " + m.text[:200]) if m.type == "error" else None)
                page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_function("() => !!window.scisketchExport && !!window.scisketchExport.getStageJson", timeout=60000)
                page.evaluate("async (sg) => { await window.scisketchExport.loadSketch(sg); }", doc)
                try:
                    page.evaluate("async (id) => { await window.scisketchExport.renderSlide(id); await window.scisketchExport.waitUntilReady(); }", slide.get("id") or "slide-0")
                except Exception as exc:  # noqa: BLE001 - the editor itself could not draw this slide
                    print(f"{name}__{index:02d}: EDITOR FAILED TO RENDER: {str(exc)[:90]} | errors: {errors[:3]}")
                    page.context.close()
                    continue
                # PPTX first: the editor's lint measurement hides and restores texts and leaves the page in a state that changes what its PPTX export sees
                out = page.evaluate(
                    """async (r) => {
                        const pptx = await window.scisketchExport.capturePptxSlide({ grayscale: false, pixelRatio: 1 }).catch((e) => ({ error: String(e) }));
                        return {
                            pptx,
                            png: (await window.scisketchExport.capturePng({ pixelRatio: r })).dataUrl,
                            stage: await window.scisketchExport.getStageJson(),
                            measure: await window.scisketchExport.measureSlide(),
                        };
                    }""",
                    args.ratio,
                )
                stem = f"{name}__{index:02d}"
                (REF_DIR / f"{stem}.png").write_bytes(data_url_to_bytes(out["png"]))
                (REF_DIR / f"{stem}.stage.json").write_text(json.dumps(out["stage"]))
                (REF_DIR / f"{stem}.measure.json").write_text(json.dumps(out["measure"]))
                (REF_DIR / f"{stem}.pptx.json").write_text(json.dumps(out["pptx"]))
                print(f"{stem}: {len(slide['sceneGraph']['nodes'])} nodes" + (f"  page errors: {errors[:2]}" if errors else ""))
                page.context.close()
        browser.close()


if __name__ == "__main__":
    main()
