"""Compare the lint measurement (window.scisketchExport.measureSlide) of the LEAN page with the editor's, for every golden slide.

    .venv/bin/python tools/lean/compare_measure.py [--only slides_5a30380a]

The slide lint (Java SlideLint) judges layout from these numbers, so they must match: ids, types, draw order, bounds, wrapped text lines,
widest line, fonts and the colour behind each text.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from compare import LEAN_PAGE  # noqa: E402
from golden import LEAN_DIR, REF_DIR  # noqa: E402

EPS = 0.2  # px: the lint rounds to 0.01 and its thresholds are whole pixels; bundled Roboto differs from the served one by ~0.1px per text


def close(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= EPS
    return a == b


def diff(path: str, a, b, out: list[str]) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            diff(f"{path}.{k}", a.get(k), b.get(k), out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} items vs {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            diff(f"{path}[{i}]", x, y, out)
    elif not close(a, b):
        out.append(f"{path}: editor={a!r} lean={b!r}")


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
                ref_file = REF_DIR / f"{stem}.measure.json"
                if not ref_file.exists():
                    continue
                page = browser.new_context(viewport={"width": 1920, "height": 1080}).new_page()
                page.goto(LEAN_PAGE.as_uri())
                page.evaluate("async (p) => { await window.scisketchExport.loadSketch(p); }", payload)
                page.evaluate("async (id) => { await window.scisketchExport.renderSlide(id); await window.scisketchExport.waitUntilReady(); }", slide["id"])
                got = page.evaluate("async () => await window.scisketchExport.measureSlide()")
                page.context.close()
                ref = json.loads(ref_file.read_text())
                # compare by node id (both sort by walk order, but be explicit)
                ref_nodes = {n["id"]: n for n in ref["nodes"]}
                got_nodes = {n["id"]: n for n in got["nodes"]}
                problems: list[str] = []
                diff("canvas", ref["canvas"], got["canvas"], problems)
                for nid in sorted(set(ref_nodes) | set(got_nodes)):
                    if nid not in got_nodes:
                        problems.append(f"node {nid}: missing in lean")
                    elif nid not in ref_nodes:
                        problems.append(f"node {nid}: only in lean")
                    else:
                        diff(f"node {nid}", ref_nodes[nid], got_nodes[nid], problems)
                total += 1
                if problems:
                    bad += 1
                    print(f"{stem}: {len(problems)} differences, e.g. {problems[:3]}")
                else:
                    print(f"{stem}: measurements identical ({len(ref_nodes)} objects)")
        browser.close()
    print(f"\n{total - bad}/{total} slides with identical measurements")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
