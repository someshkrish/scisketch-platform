"""Synthetic golden documents that exercise every node type and effect the editor's renderer knows (the real decks only use nine).

    .venv/bin/python tools/lean/make_synthetic.py

Writes <golden>/slides_synth_*.json, which then go through the same pipeline as the real sketches
(capture_reference.py -> prepare_inlined.py -> KonvaGoldenExportTest -> compare.py / compare_measure.py).
"""
from __future__ import annotations

import json
import sys
from itertools import count
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from golden import GOLDEN_DIR  # noqa: E402

W, H = 960, 540


class Slide:
    def __init__(self, title: str, colour: str = "#FFFFFF"):
        self.title, self.colour = title, colour
        self.id = f"slide-{title.lower().replace(' ', '-')}"
        self.root = f"{self.id}-root"
        self.nodes = {self.root: {"id": self.root, "type": "root", "parent": None, "children": [], "transform": tf(0, 0), "properties": {}}}
        self._n = count(1)

    def add(self, type_: str, x: float, y: float, rotation: float = 0, parent: str | None = None, scale=(1, 1), **props) -> str:
        nid = f"{type_}-{next(self._n)}"
        parent = parent or self.root
        props = {"opacity": 1, "visible": True, "draggable": True, "locked": False, **props}
        self.nodes[nid] = {"id": nid, "type": type_, "parent": parent, "children": [], "transform": tf(x, y, rotation, *scale), "properties": props}
        self.nodes[parent]["children"].append(nid)
        return nid

    def group(self, x: float, y: float, rotation: float = 0, parent: str | None = None, scale=(1, 1), **props) -> str:
        return self.add("group", x, y, rotation, parent, scale, **props)

    def label(self, x: float, y: float, text: str) -> None:
        self.add("text", x, y, text=text, fontSize=10, fontFamily="Arial", fill="#555555", width=150)

    def doc_layer(self, order: int) -> dict:
        return {"id": self.id, "order": order, "title": self.title, "active": order == 0, "colour": self.colour, "width": W, "height": H,
                "sceneGraph": {"root": self.root, "nodes": self.nodes}}


def tf(x: float, y: float, rotation: float = 0, sx: float = 1, sy: float = 1) -> dict:
    return {"x": x, "y": y, "rotation": rotation, "scaleX": sx, "scaleY": sy, "skewX": 0, "skewY": 0}


def grid(i: int, cols: int = 6, cw: int = 150, ch: int = 110, x0: int = 20, y0: int = 20) -> tuple[int, int]:
    return x0 + (i % cols) * cw, y0 + (i // cols) * ch


# ── slide: basic shapes and effects ───────────────────────────────────────────────────────────────────────────────────────────

def shapes_slide() -> Slide:
    s = Slide("Shapes")
    base = {"fill": "#4A90E2", "stroke": "#1a365d", "strokeWidth": 3}
    cases = [
        ("rect", dict(width=100, height=60, **base)),
        ("rect", dict(width=100, height=60, cornerRadius=16, **base)),
        ("rect", dict(width=100, height=60, strokePosition="inside", **base)),
        ("rect", dict(width=100, height=60, strokePosition="outside", **base)),
        ("rect", dict(width=100, height=60, fillConfig={"type": "linear", "angle": 45, "stops": [{"offset": 0, "color": "#ff0066"}, {"offset": 1, "color": "#3300ff"}]}, stroke="#000", strokeWidth=2)),
        ("rect", dict(width=100, height=60, fillConfig={"type": "radial", "stops": [0, "#ffee00", 1, "#cc0000"]}, stroke="#000", strokeWidth=2)),
        ("rect", dict(width=100, height=60, dropShadow={"enabled": True, "x": 6, "y": 6, "blur": 8, "color": "#000000", "opacity": 0.6}, **base)),
        ("rect", dict(width=100, height=60, innerShadow={"enabled": True, "x": 4, "y": 4, "blur": 10, "color": "#000000", "opacity": 0.7}, **base)),
        ("rect", dict(width=100, height=60, glowEffect={"enabled": True, "blur": 14, "color": "#00ffcc", "opacity": 0.9}, **base)),
        ("rect", dict(width=100, height=60, blendMode="multiply", opacity=0.7, dash=[10, 5], **base)),
        ("rect", dict(width=100, height=60, dash=8, **base)),
        ("rect", dict(width=100, height=60, fill={"type": "linear-gradient", "colorStops": [0, "#ff0000", 1, "#0000ff"]}, stroke="#000", strokeWidth=1)),
        ("circle", dict(radius=45, **base)),
        ("circle", dict(radius=45, strokePosition="inside", **base)),
        ("circle", dict(radius=45, strokePosition="outside", **base)),
        ("circle", dict(radius=45, fillConfig={"type": "radial", "stops": [0, "#ffffff", 1, "#0044aa"]}, stroke="#000", strokeWidth=2)),
        ("circle", dict(radius=45, innerShadow={"enabled": True, "x": 3, "y": 3, "blur": 8, "color": "#220044", "opacity": 0.8}, **base)),
        ("circle", dict(radius=45, dropShadow={"enabled": True, "x": 5, "y": 5, "blur": 6, "color": "#333333", "opacity": 0.5}, **base)),
        ("regularPolygon", dict(sides=5, radius=45, **base)),
        ("regularPolygon", dict(sides=6, radius=45, innerShadow={"enabled": True, "x": 3, "y": 3, "blur": 8, "color": "#000000", "opacity": 0.6}, **base)),
        ("triangle", dict(radius=45, **base)),
        ("pentagon", dict(radius=45, **base)),
        ("hexagon", dict(radius=45, fillConfig={"type": "linear", "angle": 0, "stops": [0, "#00cc88", 1, "#005544"]}, stroke="#003", strokeWidth=2)),
        ("star", dict(numPoints=6, innerRadius=22, outerRadius=48, **base)),
        ("wedge", dict(radius=48, angle=70, **base)),
        ("ring", dict(innerRadius=26, outerRadius=48, **base)),
        ("arc", dict(innerRadius=26, outerRadius=48, angle=120, **base)),
        ("path", dict(pathData="M0 40 C 20 -20, 60 90, 100 20 S 80 60 110 50", fill=None, stroke="#c2410c", strokeWidth=5, lineCap="round")),
        ("path", dict(pathData="M0 0 L90 0 L90 60 L45 90 L0 60 Z", fill="#fbbf24", stroke="#92400e", strokeWidth=3)),
        ("bioPath", dict(pathData="M0 30 Q 45 -30 90 30 T 90 80 L 0 80 Z", fill="#a7f3d0", stroke="#065f46", strokeWidth=3)),
    ]
    for i, (t, props) in enumerate(cases):
        x, y = grid(i)
        cx = x + (45 if t in ("circle", "regularPolygon", "triangle", "pentagon", "hexagon", "star", "wedge", "ring", "arc") else 0)
        cy = y + (45 if t in ("circle", "regularPolygon", "triangle", "pentagon", "hexagon", "star", "wedge", "ring", "arc") else 5)
        s.add(t, cx, cy, rotation=(15 if i % 7 == 3 else 0), **props)
    return s


# ── slide: text ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

def text_slide() -> Slide:
    s = Slide("Text", "#FBF9F4")
    t = dict(fontFamily="Arial", fontSize=22, fill="#14213D")
    cases = [
        dict(text="Plain text", **t),
        dict(text="Bold italic Helvetica", fontStyle="bold italic", **{**t, "fontFamily": "Helvetica"}),
        dict(text="Centered inside a fixed width box that wraps onto several lines", width=240, align="center", **t),
        dict(text="Right aligned text in a box", width=240, align="right", **t),
        dict(text="One\nTwo\nThree", listStyle="bullet", **t),
        dict(text="First\nSecond\nThird", listStyle="number", indent=1, **t),
        dict(text="Indented only", indent=2, **t),
        dict(text="Shadowed", textShadow={"enabled": True, "color": "#880000", "x": 3, "y": 3}, fontSize=34, **{k: v for k, v in t.items() if k != "fontSize"}),
        dict(text="Background pill", bgFill="#fde68a", bgPadding=10, bgCornerRadius=12, bgStroke="#92400e", bgStrokeWidth=2, **t),
        dict(text="Wrapped with background and width", width=220, bgFill="#bfdbfe", bgPadding=8, **t),
        dict(text="Curved circular", curve="Circular", curveAmount=60, width=300, **t),
        dict(text="Wave text goes here", curve="Wave", curveAmount=50, width=300, **t),
        dict(text="S curve text", curve="S-Curve", curveAmount=50, width=300, bgFill="#e9d5ff", bgPadding=6, **t),
        dict(text="Spaced out", letterSpacing=6, lineSpacing=1.6, width=250, **t),
        dict(text="Bottom aligned\nmiddle", vAlign="middle", width=200, height=90, **t),
        dict(text="Underlined", textDecoration="underline", **t),
        dict(text="Not a list: none", listStyle="none", **t),
        dict(text="Time New Roman", **{**t, "fontFamily": "Times New Roman"}),
        dict(text="Courier New", **{**t, "fontFamily": "Courier New"}),
        dict(text="Georgia serif", **{**t, "fontFamily": "Georgia"}),
    ]
    for i, props in enumerate(cases):
        x, y = grid(i, cols=3, cw=310, ch=82, x0=20, y0=15)
        s.add("text", x, y, rotation=(-6 if i == 12 else 0), **props)
    return s


# ── slide: lines and arrows ───────────────────────────────────────────────────────────────────────────────────────────────────

def lines_slide() -> Slide:
    s = Slide("Lines")
    line = dict(stroke="#1f2937", strokeWidth=4)
    cases = [
        ("line", dict(points=[0, 0, 110, 40], **line)),
        ("arrow", dict(points=[0, 0, 110, 40], **line)),
        ("arrow", dict(points=[0, 40, 110, 0], arrowStart="arrow", arrowEnd="arrow", **line)),
        ("line", dict(points=[0, 0, 110, 40], arrowStart="filled", arrowEnd="circle", **line)),
        ("line", dict(points=[0, 0, 110, 40], arrowStart="square", arrowEnd="diamond", **line)),
        ("line", dict(points=[0, 0, 110, 40], arrowStart="tee", arrowEnd="open", **line)),
        ("line", dict(points=[0, 0, 110, 40], arrowEnd="halfArrow", **line)),
        ("arrow", dict(points=[0, 0, 110, 50], lineType="curve", **line)),
        ("arrow", dict(points=[0, 0, 110, 50], lineType="elbow", **line)),
        ("line", dict(points=[0, 0, 140, 30], lineType="wavy", **line)),
        ("line", dict(points=[0, 0, 140, 30], lineType="zigzag", **line)),
        ("arrow", dict(points=[0, 0, 110, 40], lineEffect="shadow", **line)),
        ("arrow", dict(points=[0, 0, 110, 40], lineEffect="glow", lineEffectColor="#22d3ee", lineEffectIntensity=40, **line)),
        ("arrow", dict(points=[0, 0, 110, 40], lineEffect="outline", lineEffectColor="#fde68a", **line)),
        ("line", dict(points=[0, 0, 110, 40], dash=[10, 6], **line)),
        ("polyline", dict(points=[0, 40, 40, 0, 80, 40, 120, 0], **line)),
        ("connector", dict(points=[0, 0, 100, 60], arrowEnd="arrow", **line)),
        ("arrow", dict(points=[0, 0, 110, 40], arrowEndSize=200, arrowStartSize=60, arrowStart="arrow", **line)),
        ("line", dict(points=[0, 0, 100, 0, 100, 50], **line)),
        ("pattern-line", dict(points=[0, 0, 60, 30, 130, 10, 160, 50], iconUrl="/api/s3/download/icon-1", iconWidth=22, iconHeight=22, spacing=26, stroke="#888", strokeWidth=2)),
        ("pattern-line", dict(points=[0, 0, 120, 40], stroke="#0f766e", strokeWidth=3)),
        ("freehand", dict(points=[0, 20, 30, 0, 60, 40, 90, 10, 120, 45], stroke="#7c3aed", strokeWidth=4)),
        ("freehand", dict(points=[0, 20, 30, 0, 60, 40, 90, 10, 120, 45], stroke="#7c3aed", strokeWidth=3, lineStyle="double")),
        ("pencil", dict(points=[0, 20, 30, 0, 60, 40, 90, 10, 120, 45], stroke="#be123c", strokeWidth=2, lineStyle="multiple")),
    ]
    for i, (t, props) in enumerate(cases):
        x, y = grid(i, cols=4, cw=230, ch=85, x0=30, y0=25)
        s.add(t, x, y, rotation=(20 if i == 15 else 0), **props)
    return s


# ── slide: diagram and biology shapes ─────────────────────────────────────────────────────────────────────────────────────────

def diagram_slide() -> Slide:
    s = Slide("Diagram shapes", "#F8FAFC")
    types = ["diamond", "parallelogram", "trapezoid", "heart", "cloud", "cross", "arrowShape", "database", "document", "delay", "storedData", "flowOr",
             "bioCell", "bioMitochondria", "bioProtein", "bioRibosome", "bioDNA", "bioChromosome", "bioNeuron", "bioVirus", "bioAntibody", "bioEnzyme",
             "bioAnimalCell", "bioPlantCell", "bioBasePair", "bioProteinChain"]
    for i, t in enumerate(types):
        x, y = grid(i, cols=6, cw=155, ch=100, x0=75, y0=55)
        props = {}
        if i % 5 == 1:
            props["fillConfig"] = {"type": "linear", "angle": 60, "stops": [0, "#fecaca", 1, "#7f1d1d"]}
        elif i % 5 == 2:
            props["fill"] = "#fde68a"; props["stroke"] = "#78350f"; props["strokeWidth"] = 3
        elif i % 5 == 3:
            props["innerShadow"] = {"enabled": True, "x": 3, "y": 3, "blur": 8, "color": "#000000", "opacity": 0.6}
        s.add(t, x, y, rotation=(10 if i % 4 == 0 else 0), **props)
    return s


# ── slide: images, groups, visibility ─────────────────────────────────────────────────────────────────────────────────────────

def images_slide() -> Slide:
    s = Slide("Images and groups", "#EEF2FF")
    img = dict(url="/api/s3/download/placeholder", width=120, height=90)
    cases = [
        dict(**img),
        dict(crop={"x": 20, "y": 10, "width": 80, "height": 60}, **img),
        dict(saturation=180, **img),
        dict(hue=40, luminance=10, **img),
        dict(blur=4, **img),
        dict(brightness=25, contrast=20, **img),
        dict(grayscale=True, **img),
        dict(invert=True, **img),
        dict(enhance=40, **img),
        dict(colorOverlay="#ff8800", **img),
        dict(glow=12, glowColor="#22d3ee", **img),
        dict(dropShadow={"enabled": True, "x": 6, "y": 6, "blur": 6, "color": "#000", "opacity": 0.5}, **img),
    ]
    for i, props in enumerate(cases):
        x, y = grid(i, cols=4, cw=230, ch=105, x0=20, y0=15)
        s.add("image", x, y, rotation=(8 if i == 5 else 0), **props)
    # groups with their own transform, a nested group, a hidden node, a locked parent
    g = s.group(20, 440, rotation=-5, scale=(1, 1))
    s.add("rect", 0, 0, parent=g, width=90, height=50, fill="#34d399", stroke="#064e3b", strokeWidth=3)
    s.add("text", 8, 14, parent=g, text="In group", fontSize=18, fontFamily="Arial", fill="#064e3b")
    inner = s.group(110, 10, rotation=10, parent=g, scale=(0.8, 0.8))
    s.add("circle", 25, 25, parent=inner, radius=25, fill="#f472b6", stroke="#831843", strokeWidth=2)
    s.add("rect", 300, 450, width=80, height=40, fill="#f87171", visible=False)
    locked = s.group(420, 440, locked=True)
    s.add("rect", 0, 0, parent=locked, width=80, height=50, fill="#a78bfa", stroke="#4c1d95", strokeWidth=2)
    faded = s.group(540, 440, opacity=0.4)
    s.add("rect", 0, 0, parent=faded, width=80, height=50, fill="#111827")
    s.add("rect", 660, 440, scale=(1.5, 0.7), width=80, height=50, fill="#fb923c", stroke="#7c2d12", strokeWidth=2)
    s.add("text", 780, 440, text="Unknown type below", fontSize=12, fontFamily="Arial", fill="#444", width=150)
    s.add("sparkle-unknown", 780, 480, width=40, height=40, fill="#000")  # the editor draws nothing for a type it does not know
    return s


def main() -> None:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for slide_fn in (shapes_slide, text_slide, lines_slide, diagram_slide, images_slide):
        s = slide_fn()
        doc = {"name": s.title, "colour": s.colour, "width": W, "height": H, "version": "2.0", "layers": [s.doc_layer(0)]}
        out = GOLDEN_DIR / f"slides_synth_{s.title.lower().replace(' ', '_')}.json"
        out.write_text(json.dumps(doc))
        print("wrote", out.name, len(s.nodes), "nodes")


if __name__ == "__main__":
    main()
