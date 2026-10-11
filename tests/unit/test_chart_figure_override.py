"""Charts drawn for a placement: a figure size in inches and an optional missing title, set per render through `figure_override` so no builder knows."""
from __future__ import annotations

import io

import pytest
from PIL import Image

from app.services.charts.registry import CHART_BUILDERS
from app.services.charts.style import fig_size, figure_override, render_dpi_override
from app.services.rendering.render_service import render_chart_png

BAR = {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}], "title": "A rather long chart title", "x_label": "x", "y_label": "y"}
PIE = {"data": [{"label": "Alpha", "value": 1}, {"label": "Beta", "value": 3}], "title": "Pie title", "graphType": "donut"}


def _size(png: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(png)).size


def test_fig_size_is_the_builders_own_unless_overridden():
    assert fig_size((9, 5.5)) == (9, 5.5)
    with figure_override(5.6, 3.4):
        assert fig_size((9, 5.5)) == (5.6, 3.4)
    assert fig_size((9, 5.5)) == (9, 5.5), "the override is scoped to its block"


def test_a_lone_width_keeps_the_builders_proportions_and_sizes_are_clamped():
    with figure_override(width_in=4.5):
        w, h = fig_size((9, 5.5))
        assert w == 4.5 and h == pytest.approx(2.75)
    with figure_override(0.5, 99):
        assert fig_size((9, 5.5)) == (2.0, 20.0)


def test_the_picture_is_about_the_requested_figure_size_times_dpi():
    with render_dpi_override(100):
        native = _size(CHART_BUILDERS["bar"](BAR, "png"))
    with render_dpi_override(100), figure_override(5.0, 3.0):
        small = _size(CHART_BUILDERS["bar"](BAR, "png"))
    assert native[0] > 700, native                         # 9 in x 100 dpi, tight-cropped
    assert 400 <= small[0] <= 520, small                    # 5 in x 100 dpi, tight-cropped
    assert small[0] < native[0] * 0.65


def test_text_keeps_its_point_size_so_it_is_a_larger_share_of_a_smaller_figure():
    """The same 12 pt axis text takes more of a 5 in figure than of a 9 in one: dark (text) pixels per picture area rise."""
    def ink(png: bytes) -> float:
        im = Image.open(io.BytesIO(png)).convert("RGBA")
        px = list(im.getdata())
        return sum(1 for r, g, b, a in px if a > 128 and r < 100 and g < 100 and b < 100) / len(px)

    with render_dpi_override(100):
        native = CHART_BUILDERS["bar"](BAR, "png")
    with render_dpi_override(100), figure_override(5.0, 3.0):
        small = CHART_BUILDERS["bar"](BAR, "png")
    assert ink(small) > ink(native)


def test_the_title_can_be_left_out_and_the_picture_gets_shorter():
    with render_dpi_override(100), figure_override(6.0, 3.6, show_title=True):
        with_title = _size(CHART_BUILDERS["bar"](BAR, "png"))
    with render_dpi_override(100), figure_override(6.0, 3.6, show_title=False):
        without = _size(CHART_BUILDERS["bar"](BAR, "png"))
    assert without[1] < with_title[1], (with_title, without)   # tight bbox: no title row


def test_pie_and_donut_labels_follow_the_tick_size():
    big = dict(PIE, style={"tick_fontsize": 18})
    small = dict(PIE, style={"tick_fontsize": 6})
    with render_dpi_override(100):
        a = _size(CHART_BUILDERS["pie"](big, "png"))
        b = _size(CHART_BUILDERS["pie"](small, "png"))
    assert a != b   # the labels are drawn at the requested size: the tight crop around them differs


def test_the_internal_render_function_threads_the_options_through():
    png = render_chart_png(chart_type="bar", body=BAR, dpi=100, fig_width_in=5.0, fig_height_in=3.0, show_title=False)
    assert png.startswith(b"\x89PNG") and _size(png)[0] < 560
    default = render_chart_png(chart_type="bar", body=BAR, dpi=100)
    assert _size(default)[0] > 700, "no options = exactly as before"


@pytest.mark.parametrize("slug", sorted(CHART_BUILDERS))
def test_every_chart_type_still_draws_on_a_small_figure_without_a_title(slug):
    from tests.unit.test_chart_builders_smoke import _PAYLOADS
    with figure_override(5.0, 3.0, show_title=False):
        png = CHART_BUILDERS[slug](dict(_PAYLOADS[slug]), "png")
    assert png.startswith(b"\x89PNG")
