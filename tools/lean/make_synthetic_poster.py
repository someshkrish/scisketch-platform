"""Synthetic POSTER documents in the saved format (see PosterOps.java): a title banner and sections with headers, text blocks, image frames
(contain / cover / fill, scaled and offset), captions, custom borders and an empty block.

    .venv/bin/python tools/lean/make_synthetic_poster.py

Writes <golden>/poster_synth_*.json. (The local dev database holds only empty posters, so these stand in for real ones.)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from golden import GOLDEN_DIR, placeholder_png  # noqa: E402

LOREM = ("Phage therapy revisited. Antibiotic resistance is rising worldwide, and lytic bacteriophages are an old idea with new data behind it. "
         "We compared cocktails against single phages in a murine wound model and measured clearance at 24 and 72 hours. ") * 2


def tf() -> dict:
    return {"x": 0, "y": 0, "rotation": 0, "scaleX": 1, "scaleY": 1, "skewX": 0, "skewY": 0}


def text_props(kind: str, text: str, **over) -> dict:
    base = {"text": text, "fontFamily": "Roboto", "textDecoration": "none", "listStyle": "none"}
    if kind == "header":
        base.update(fontSize=48, fontWeight="bold", textColor="#FFFFFF", textAlign="center", verticalAlign="middle", lineHeight=1)
    elif kind == "caption":
        base.update(fontSize=24, fontWeight="bold", textColor="#000000", textAlign="left", verticalAlign="top", lineHeight=1, fill="transparent")
    else:
        base.update(fontSize=30, fontWeight="bold", textColor="#000000", textAlign="justify", verticalAlign="top", lineHeight=1.15)
    base.update(over)
    return base


def build() -> dict:
    nodes: dict[str, dict] = {"root": {"id": "root", "type": "root", "parent": None, "children": [], "transform": tf(), "properties": {}}}
    layout: dict[str, dict] = {}

    def add(nid: str, type_: str, sub: str, parent: str, props: dict) -> None:
        nodes[nid] = {"id": nid, "type": type_, "subType": sub, "parent": parent, "children": [], "transform": tf(), "properties": props, "metadata": {}}
        nodes[parent]["children"].append(nid)

    def block(parent: str, nid: str, type_: str, sub: str, props: dict, cell: tuple[float, float, float, float]) -> None:
        add(nid, type_, sub, parent, props)
        r, c, rs, cs = cell
        nodes[parent]["properties"]["contentLayoutState"][nid] = {"id": nid, "row": r, "col": c, "rowSpan": rs, "colSpan": cs}

    def section(sid: str, kind: str, cell: tuple[float, float, float, float], cols: int, rows: int, header: str | None = None, **props) -> None:
        base = {"contentLayoutState": {}, "contentNumCols": cols, "contentNumRows": rows, "contentMargin": 24}
        if kind == "title":
            base.update(fillColor="#0F3320", textColor="#FFFFFF")
        else:
            base.update(fillColor="#FFFFFF", headerColor="#1A5C35", headerTextColor="#FFFFFF", headerHeight=72)
        base.update(props)
        add(sid, "group", kind, "root", base)
        r, c, rs, cs = cell
        layout[sid] = {"id": sid, "row": r, "col": c, "rowSpan": rs, "colSpan": cs}
        if header is not None:
            add(f"{sid}-header", "text", "header", sid, text_props("header", header))

    section("title-1", "title", (0, 0, 0.3, 3), 1, 1)
    block("title-1", "text-title", "text", "text", text_props("text", "Cocktails beat single phages in a mouse wound model", fontSize=96, textColor="#FFFFFF", textAlign="center", verticalAlign="middle"), (0, 0, 1, 1))

    section("section-1", "section", (0.3, 0, 1.7, 1), 1, 3, header="Introduction")
    block("section-1", "text-1", "text", "text", text_props("text", LOREM, fontSize=34), (0, 0, 1.1, 1))
    block("section-1", "img-1", "group", "imageContainer", {"url": "/api/s3/download/p1", "objectFit": "contain", "fillColor": "#F3F4F6"}, (1.1, 0, 1.4, 1))
    block("section-1", "cap-1", "text", "caption", text_props("caption", "Figure 1. Plaque assay of the phage panel.", fontStyle="italic"), (2.5, 0, 0.5, 1))
    nodes["cap-1"]["properties"]["imageId"] = "img-1"

    section("section-2", "section", (0.3, 1, 0.85, 1), 1, 1, header="Image fits")
    block("section-2", "img-2", "group", "imageContainer", {"url": "/api/s3/download/p2", "objectFit": "cover", "imageScale": 1.2, "imageOffsetX": 14, "imageOffsetY": -9}, (0, 0, 1, 1))

    section("section-3", "section", (1.15, 1, 0.85, 1), 2, 1, header="Methods", sectionGap=48)
    block("section-3", "text-3a", "text", "text", text_props("text", "Cohorts\nTreated vs control\nBlinded scoring", fontSize=30, listStyle="bullet", fontWeight="normal", textAlign="left"), (0, 0, 1, 1))
    block("section-3", "text-3b", "text", "text", text_props("text", "Right aligned, underlined, on a tint.", fontSize=30, textAlign="right", textDecoration="underline", backgroundFill="#FEF3C7", textColor="#7C2D12"), (0, 1, 1, 1))

    section("section-4", "section", (0.3, 2, 1.7, 1), 1, 3, header="Results", headerColor="#B91C1C", borderEdges=["top", "bottom"], borderColor="#333333", borderWidth=3,
            headerBorderColor="#FDE68A", headerBorderWidth=4, headerBorderEdges=["bottom"], borderTopInsetStart=10, borderTopInsetEnd=10)
    block("section-4", "text-4", "text", "text", text_props("text", "Clearance reached 94% in the cocktail group; single phages 61%.", fontSize=38, textAlign="center", verticalAlign="middle", fontStyle="italic", fontWeight="normal"), (0, 0, 1, 1))
    block("section-4", "img-4", "group", "imageContainer", {"url": "/api/s3/download/p4", "objectFit": "fill", "fillColor": "#E0F2FE"}, (1, 0, 1, 1))
    block("section-4", "empty-4", "group", "empty", {}, (2, 0, 1, 1))

    return {
        "name": "Synthetic poster", "colour": "#F3F4F6", "width": 2304, "height": 1728, "version": "2.0",
        "sceneGraph": {"root": "root", "nodes": nodes}, "layoutState": layout, "numCols": 3, "numRows": 2,
        "settings": {"gap": 72, "headerHeight": 72, "contentMargin": 24, "themeName": "Forest Green"},
    }


def main() -> None:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    doc = build()
    (GOLDEN_DIR / "poster_synth_main.json").write_text(json.dumps(doc))
    with_bg = json.loads(json.dumps(doc))
    with_bg["backgroundImage"] = "/api/s3/download/bg"  # replaced by a placeholder picture when inlined
    (GOLDEN_DIR / "poster_synth_background.json").write_text(json.dumps(with_bg))
    print("wrote poster_synth_main.json and poster_synth_background.json")


if __name__ == "__main__":
    main()
