"""A chart with more series than its theme has colours gets that many DISTINCT colours (interpolated through the theme),
instead of repeating palette[i % len] and showing identical legend swatches."""
from __future__ import annotations

import itertools
import math

import matplotlib

matplotlib.use("Agg")

import matplotlib.colors as mcolors  # noqa: E402

from app.services.charts import builders  # noqa: E402
from app.services.charts.style import _srgb_to_oklab, expand_palette, resolve_palette  # noqa: E402

PASTEL_FOREST = ["#D8E2DC", "#FFE5D9", "#FFCAD4", "#F4ACB7", "#9D8189"]     # the palette in the user's chart: 5 colours
MONO_BLUE = ["#163E85", "#2563C4", "#4D8FDD", "#86B4EA", "#BFD7F5"]          # dark to light, one hue


def _dist(a, b):
    la, lb = _srgb_to_oklab(a), _srgb_to_oklab(b)
    return math.dist(la, lb)


def _all_distinct(colors, min_dist=0.02):
    return all(_dist(a, b) >= min_dist for a, b in itertools.combinations(colors, 2))


def _lightness(colors):
    return [_srgb_to_oklab(c)[0] for c in colors]


def test_enough_colours_returns_the_themes_own_first_n_unchanged():
    assert expand_palette(PASTEL_FOREST, 3) == PASTEL_FOREST[:3]
    assert expand_palette(PASTEL_FOREST, 5) == PASTEL_FOREST


def test_more_series_than_colours_gives_exactly_that_many_distinct_colours():
    colours = expand_palette(PASTEL_FOREST, 13)
    assert len(colours) == 13
    assert len(set(colours)) == 13, "no colour repeats (it used to repeat 2-3 times with 13 series)"
    assert _all_distinct(colours, 0.015)
    assert colours[0] == PASTEL_FOREST[0] and colours[-1] == PASTEL_FOREST[-1], "the theme's end colours are kept"
    assert all(mcolors.is_color_like(c) for c in colours)


def test_a_mono_ramp_is_spread_over_its_whole_range_for_any_count():
    three = expand_palette(MONO_BLUE, 3)
    assert three[0] == MONO_BLUE[0] and three[-1] == MONO_BLUE[-1], "3 series get dark, mid and light, not three dark shades"
    assert _lightness(three) == sorted(_lightness(three))
    thirteen = expand_palette(MONO_BLUE, 13)
    assert len(set(thirteen)) == 13
    lightness = _lightness(thirteen)
    assert all(b > a for a, b in zip(lightness, lightness[1:])), "steadily lighter"
    assert _all_distinct(thirteen, 0.015)
    assert expand_palette(MONO_BLUE, 1) == [MONO_BLUE[0]], "one series takes the strong end of the ramp"


def test_a_single_colour_theme_gives_shades_of_it():
    shades = expand_palette(["#1A3A8F"], 6)
    assert shades[0] == "#1A3A8F" and len(set(shades)) == 6
    lightness = _lightness(shades)
    assert all(b > a for a, b in zip(lightness, lightness[1:]))
    assert expand_palette(["#1A3A8F"], 1) == ["#1A3A8F"]


def test_bad_colours_are_dropped_and_an_empty_theme_falls_back_to_the_default():
    assert expand_palette(["#112233", "not-a-colour", "#445566"], 2) == ["#112233", "#445566"]
    assert len(expand_palette([], 4)) == 4


def test_without_a_count_the_themes_own_list_is_returned_as_before():
    assert resolve_palette({"colors": PASTEL_FOREST}) == PASTEL_FOREST
    assert len(resolve_palette({})) == 8
    assert len(resolve_palette({"colors": PASTEL_FOREST}, 13)) == 13


def _capture(monkeypatch):
    captured = {}

    def fake_save(fig, fmt, bg):
        captured["fig"] = fig
        return b"png"

    monkeypatch.setattr(builders, "save_fig_to_bytes", fake_save)
    return captured


def test_the_users_grouped_column_chart_has_13_distinct_bar_and_legend_colours(monkeypatch):
    captured = _capture(monkeypatch)
    hours = [str(h) for h in range(0, 25, 2)]
    series = [{"name": h, "points": [{"label": c, "value": i + k} for k, c in enumerate(["Control", "Drug A", "Drug B"])]} for i, h in enumerate(hours)]
    builders.build_bar_chart_bytes({"data": series, "style": {"colors": PASTEL_FOREST}})
    ax = captured["fig"].axes[0]
    bars = {mcolors.to_hex(p.get_facecolor()) for p in ax.patches}
    assert len(bars) == 13
    swatches = {mcolors.to_hex(h.get_facecolor()) for h in ax.get_legend().legend_handles}
    assert len(swatches) == 13, "every legend entry has its own colour"


def test_every_chart_that_scales_with_the_data_uses_distinct_colours(monkeypatch):
    style = {"colors": MONO_BLUE}
    captured = _capture(monkeypatch)
    builders.build_pie_chart_bytes({"data": [{"label": f"s{i}", "value": i + 1} for i in range(9)], "style": style})
    wedges = [p for p in captured["fig"].axes[0].patches]
    assert len({mcolors.to_hex(w.get_facecolor()) for w in wedges}) == 9

    captured = _capture(monkeypatch)
    series = [{"name": f"g{i}", "points": [{"x": 1, "y": i}, {"x": 2, "y": i + 1}]} for i in range(11)]
    builders.build_line_chart_bytes({"data": series, "style": style})
    lines = {mcolors.to_hex(l.get_color()) for l in captured["fig"].axes[0].get_lines() if l.get_label() and not l.get_label().startswith("_")}
    assert len(lines) == 11

    captured = _capture(monkeypatch)
    builders.build_barh_chart_bytes({"data": [{"name": f"g{i}", "points": [{"label": "m", "value": i + 1}]} for i in range(8)], "style": style})
    assert len({mcolors.to_hex(p.get_facecolor()) for p in captured["fig"].axes[0].patches}) == 8


def test_one_series_bars_are_still_one_colour_unless_colouring_by_bar_was_chosen(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_bar_chart_bytes({"data": [{"label": f"m{i}", "value": i + 1} for i in range(9)]})
    assert len({mcolors.to_hex(p.get_facecolor()) for p in captured["fig"].axes[0].patches}) == 1
    captured = _capture(monkeypatch)
    builders.build_bar_chart_bytes({"data": [{"label": f"m{i}", "value": i + 1} for i in range(9)], "style": {"colors": PASTEL_FOREST}})
    assert len({mcolors.to_hex(p.get_facecolor()) for p in captured["fig"].axes[0].patches}) == 9, "9 bars, 9 colours from a 5-colour theme"


# The editor's mono themes (GraphEditPanel PALETTES, mirrored in GraphPalettes.java): each must be recognised as a ramp so
# any number of series is spread over the whole range, dark to light.
MONO_THEMES = {
    "mono_blue": ["#163E85", "#2563C4", "#4D8FDD", "#86B4EA", "#BFD7F5"],
    "mono_green": ["#1B5A3A", "#2F8556", "#52A97F", "#8CC8A8", "#C4E3D2"],
    "mono_red": ["#7E1E16", "#C0392B", "#E0695C", "#EE9D92", "#F6C9C2"],
    "mono_purple": ["#3D1F7A", "#6439B0", "#8E6BCD", "#B59DE0", "#D9CCF0"],
    "mono_amber": ["#7A4A05", "#B87208", "#E39F1E", "#F1C265", "#F8DFA8"],
    "mono_grey": ["#2B3238", "#525B63", "#7F8991", "#AEB5BB", "#D9DDE0"],
}


def test_every_editor_mono_theme_spreads_over_its_whole_ramp_for_any_series_count():
    for name, ramp in MONO_THEMES.items():
        for n in (2, 3, 7, 13, 25):
            colours = expand_palette(ramp, n)
            assert len(colours) == n and len(set(colours)) == n, (name, n)
            assert colours[0] == ramp[0] and colours[-1] == ramp[-1], (name, n)
            lightness = _lightness(colours)
            assert all(b > a for a, b in zip(lightness, lightness[1:])), (name, n)
