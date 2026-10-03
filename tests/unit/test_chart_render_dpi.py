"""The chart render resolution is a ContextVar read by save_fig_to_bytes, so one setting changes
all 25 builders. These tests pin the three properties the import feature relies on:

  1. every chart type honours it (pixel size scales with dpi) -- including the seaborn clustermap
     builder, which saves through its own `g.savefig` rather than save_fig_to_bytes;
  2. the default is unchanged (150), and the override never leaks past its `with` block;
  3. concurrent renders at different dpi do not affect each other (ContextVar, not a global).
"""
from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from PIL import Image

from app.services.charts.registry import CHART_BUILDERS
from app.services.charts.style import DEFAULT_RENDER_DPI, current_render_dpi, render_dpi_override
from app.services.rendering.render_service import render_chart_png
from tests.unit.test_chart_builders_smoke import _PAYLOADS


def _size(png: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as img:
        return img.size


def test_default_dpi_is_150_and_override_is_scoped():
    assert current_render_dpi() == DEFAULT_RENDER_DPI == 150
    with render_dpi_override(300):
        assert current_render_dpi() == 300
        with render_dpi_override(72):
            assert current_render_dpi() == 72
        assert current_render_dpi() == 300  # inner block restored the outer value
    assert current_render_dpi() == 150  # nothing leaks out


def test_override_is_reset_even_when_the_block_raises():
    with pytest.raises(RuntimeError):
        with render_dpi_override(600):
            raise RuntimeError("boom")
    assert current_render_dpi() == 150


@pytest.mark.parametrize("chart_type", sorted(CHART_BUILDERS))
def test_every_chart_type_scales_with_dpi(chart_type):
    payload = _PAYLOADS[chart_type]
    w150, h150 = _size(render_chart_png(chart_type=chart_type, body=payload, dpi=150))
    w300, h300 = _size(render_chart_png(chart_type=chart_type, body=payload, dpi=300))
    # bbox_inches="tight" crops to content, so allow a hair of rounding either side of exactly 2x.
    assert 1.9 <= w300 / w150 <= 2.1, f"{chart_type}: width {w150} -> {w300}"
    assert 1.9 <= h300 / h150 <= 2.1, f"{chart_type}: height {h150} -> {h300}"


def test_default_render_matches_an_explicit_150():
    body = {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]}
    default = _size(CHART_BUILDERS["bar"](body, "png"))
    explicit = _size(render_chart_png(chart_type="bar", body=body, dpi=150))
    assert default == explicit


def test_concurrent_renders_at_different_dpi_do_not_interfere():
    body = {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]}

    def run(dpi: int) -> int:
        return _size(render_chart_png(chart_type="bar", body=body, dpi=dpi))[0]

    dpis = [100, 300, 100, 300, 150, 600, 150, 600]
    with ThreadPoolExecutor(max_workers=4) as pool:
        widths = list(pool.map(run, dpis))
    by_dpi: dict[int, set[int]] = {}
    for dpi, width in zip(dpis, widths):
        by_dpi.setdefault(dpi, set()).add(width)
    # Same dpi -> same width every time, and a higher dpi is always wider.
    assert all(len(v) == 1 for v in by_dpi.values()), by_dpi
    ordered = [next(iter(by_dpi[d])) for d in sorted(by_dpi)]
    assert ordered == sorted(ordered) and len(set(ordered)) == len(ordered)
