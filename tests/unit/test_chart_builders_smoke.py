"""First regression net for chart rendering: for every chart type in the registry, call the
builder with a minimal-but-valid payload and assert it produces a real PNG.

This does not assert on pixel content — it only proves each of the 25 ported
`build_X_chart_bytes` functions runs to completion without raising, on a payload shaped the
way that specific builder actually reads `req_data` (see each payload's inline comment for
which keys/branch it exercises).
"""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app.services.charts.registry import CHART_BUILDERS

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# One minimal-but-valid payload per chart-type slug, tailored to what that builder reads.
_PAYLOADS: dict[str, dict] = {
    # Flat {label, value} list -> non-series branch of build_bar_chart_bytes.
    "bar": {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]},
    # Flat {x, y} list -> non-series, non-mean_line branch of build_line_chart_bytes.
    "line": {"data": [{"x": 1, "y": 2}, {"x": 2, "y": 3}, {"x": 3, "y": 1}]},
    "barh": {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]},
    "pie": {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 3}]},
    "scatter": {"data": [{"x": 1, "y": 2}, {"x": 2, "y": 4}]},
    "heatmap": {"matrix": [[1, 2], [3, 4]], "x_labels": ["c1", "c2"], "y_labels": ["r1", "r2"]},
    "well_plate": {"data": [{"row": "A", "col": "1", "value": 5}, {"row": "B", "col": "2", "value": 7}]},
    # {label, values} dict shape -> the raw-values-dict branch (no x_col/y_col given).
    "box": {"data": [{"label": "G1", "values": [1, 2, 3, 4]}, {"label": "G2", "values": [2, 3, 4, 5]}]},
    "violin": {"data": [{"label": "G1", "values": [1, 2, 3, 4]}, {"label": "G2", "values": [2, 3, 4, 5]}]},
    "mixed-traces": {
        "traces": [{"x": [1, 2, 3], "y": [1, 4, 9], "mode": "lines+markers", "name": "s1"}],
        "layout": {"title": "Mixed"},
    },
    # Plain list of numbers -> the non-column branch of build_histogram_chart_bytes.
    "histogram": {"data": [1, 2, 3, 4, 5, 2, 3, 4, 5, 5]},
    "bubble": {"data": [{"x": 1, "y": 2, "z": 5}, {"x": 2, "y": 3, "z": 8}]},
    "radar": {"data": [{"name": "Group 1", "a": 1, "b": 2, "c": 3}], "labels": ["a", "b", "c"]},
    "volcano": {"data": [{"logFC": 2.5, "pvalue": 0.001}, {"logFC": -2.0, "pvalue": 0.01}, {"logFC": 0.1, "pvalue": 0.9}]},
    "swarm": {"data": [{"group": "A", "value": 1}, {"group": "A", "value": 2}, {"group": "B", "value": 3}]},
    "survival": {
        "data": [
            {"time": 5, "event": 1, "group": "A"},
            {"time": 10, "event": 0, "group": "A"},
            {"time": 3, "event": 1, "group": "B"},
            {"time": 8, "event": 1, "group": "B"},
        ]
    },
    "ternary": {"data": [{"top": 0.3, "left": 0.3, "right": 0.4}, {"top": 0.5, "left": 0.2, "right": 0.3}]},
    "doseresponse": {
        "data": [
            {"concentration": 0.1, "response": 10},
            {"concentration": 1, "response": 30},
            {"concentration": 10, "response": 70},
            {"concentration": 100, "response": 90},
        ]
    },
    "enzymekinetics": {
        "data": [
            {"substrate": 1, "velocity": 5},
            {"substrate": 2, "velocity": 8},
            {"substrate": 5, "velocity": 12},
            {"substrate": 10, "velocity": 15},
        ]
    },
    "clusteredheatmap": {
        "data": [{"a": 1, "b": 2}, {"a": 3, "b": 4}, {"a": 5, "b": 1}, {"a": 2, "b": 9}],
        "columns": ["a", "b"],
    },
    "pcabiplot": {
        "data": [
            {"a": 1, "b": 2, "c": 1},
            {"a": 3, "b": 4, "c": 2},
            {"a": 5, "b": 1, "c": 9},
            {"a": 2, "b": 9, "c": 3},
        ],
        "columns": ["a", "b", "c"],
    },
    "circos": {"data": [{"source": "A", "target": "B"}, {"source": "B", "target": "C"}, {"source": "C", "target": "A"}]},
    "sequencelogo": {"data": [{"sequence": "ACGT"}, {"sequence": "ACGA"}, {"sequence": "TCGT"}]},
    "violinjitter": {"data": [{"category": "A", "value": 1}, {"category": "A", "value": 2}, {"category": "B", "value": 3}]},
    "dendrogram": {
        "data": [{"a": 1, "b": 2}, {"a": 3, "b": 4}, {"a": 5, "b": 1}, {"a": 2, "b": 9}],
        "columns": ["a", "b"],
    },
}


@pytest.mark.parametrize("chart_type,builder", sorted(CHART_BUILDERS.items()))
def test_builder_produces_valid_png(chart_type, builder):
    assert chart_type in _PAYLOADS, f"No smoke-test payload defined for chart type {chart_type!r}"
    req_data = _PAYLOADS[chart_type]

    result = builder(req_data, "png")

    assert isinstance(result, (bytes, bytearray))
    assert result[:8] == PNG_MAGIC, f"{chart_type}: output does not start with the PNG magic number"

    # PIL.Image.verify() raises on a truncated/corrupt PNG.
    Image.open(io.BytesIO(result)).verify()


def test_all_registered_chart_types_have_a_payload():
    missing = set(CHART_BUILDERS) - set(_PAYLOADS)
    assert not missing, f"Registry has chart types with no smoke-test payload: {missing}"
