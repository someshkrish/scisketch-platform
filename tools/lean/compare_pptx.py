"""Compare the PPTX slide XML (window.scisketchExport.capturePptxSlide) of the LEAN page with the editor's, for every golden slide.

    .venv/bin/python tools/lean/compare_pptx.py [--only synth]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from compare import LEAN_PAGE  # noqa: E402
from golden import LEAN_DIR, REF_DIR  # noqa: E402


def norm(xml: str) -> str:
    # ids that depend on the order/timing of generation are not part of the look
    return re.sub(r'\\s+', ' ', xml or '').strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    bad = total = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        for path in sorted(LEAN_DIR.glob("*.json")):
            if args.only and args.only not in path.stem:
                continue
            payload = json.loads(path.read_text())
            for index, slide in enumerate(payload["slides"]):
                stem = f"{path.stem}__{index:02d}"
                ref_file = REF_DIR / f"{stem}.pptx.json"
                if not ref_file.exists():
                    continue
                ref = json.loads(ref_file.read_text())
                page = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
                page.goto(LEAN_PAGE.as_uri())
                page.evaluate("async (p) => { await window.scisketchExport.loadSketch(p); }", payload)
                page.evaluate("async (id) => { await window.scisketchExport.renderSlide(id); await window.scisketchExport.waitUntilReady(); }", slide["id"])
                got = page.evaluate("async () => await window.scisketchExport.capturePptxSlide({ grayscale: false, pixelRatio: 1 }).catch((e) => ({ error: String(e) }))")
                page.context.close()
                total += 1
                if "error" in ref or "error" in got:
                    ok = ref.get("error") == got.get("error")
                    note = f"editor={str(ref.get('error'))[:60]} lean={str(got.get('error'))[:60]}"
                else:
                    same_xml = norm(ref["xml"]) == norm(got["xml"])
                    same_media = [m.get("name") for m in ref["mediaFiles"]] == [m.get("name") for m in got["mediaFiles"]]
                    same_size = (ref["emuW"], ref["emuH"]) == (got["emuW"], got["emuH"])
                    ok = same_xml and same_media and same_size
                    note = f"xml {'same' if same_xml else 'DIFFERS'}, {len(got['mediaFiles'])} media {'same' if same_media else 'DIFFER'}, page {'same' if same_size else 'DIFFERS'}"
                    if not same_xml:
                        a, b = norm(ref["xml"]), norm(got["xml"])
                        k = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
                        note += f" (first difference at char {k}: editor ...{a[max(0, k - 40):k + 60]!r}  lean ...{b[max(0, k - 40):k + 60]!r})"
                bad += 0 if ok else 1
                print(f"{stem}: {'ok  ' if ok else 'FAIL'} {note}")
        browser.close()
    print(f"\n{total - bad}/{total} slides with identical PPTX XML")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
