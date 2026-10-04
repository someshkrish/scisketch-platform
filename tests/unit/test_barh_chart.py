"""Horizontal bar chart: axis titles and row order.

The client and the MCP payload builder send the same request shape for every bar-style chart: `x_label` names the
CATEGORY column and `y_label` the VALUE column. On a horizontal chart the categories run down the vertical axis, so the
builder must put the titles on the opposite axes from a vertical chart, and put the first row at the top so a ranked
list reads top-down.
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

from app.services.charts import builders  # noqa: E402


def _capture(monkeypatch):
    """Run the builder but keep the figure instead of encoding it, so axes can be inspected."""
    captured = {}

    def fake_save(fig, fmt, bg):
        captured["fig"] = fig
        return b"png"

    monkeypatch.setattr(builders, "save_fig_to_bytes", fake_save)
    return captured


def test_titles_sit_on_the_axes_that_show_them(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_barh_chart_bytes({
        "data": [{"label": "Pearson delta", "value": 0.1}, {"label": "MSE", "value": 0.3}],
        "title": "Metrics", "x_label": "Metric", "y_label": "Mean DRF",
    })
    ax = captured["fig"].axes[0]
    assert ax.get_xlabel() == "Mean DRF", "the horizontal axis shows the values"
    assert ax.get_ylabel() == "Metric", "the vertical axis lists the categories"


def test_first_row_is_drawn_at_the_top(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_barh_chart_bytes({"data": [{"label": "first", "value": 3}, {"label": "second", "value": 2}, {"label": "third", "value": 1}]})
    ax = captured["fig"].axes[0]
    assert ax.yaxis_inverted()
    assert [t.get_text() for t in ax.get_yticklabels()] == ["first", "second", "third"]


def test_grouped_series_also_read_top_down(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_barh_chart_bytes({"data": [
        {"name": "A", "points": [{"label": "m1", "value": 1}, {"label": "m2", "value": 2}]},
        {"name": "B", "points": [{"label": "m1", "value": 2}, {"label": "m2", "value": 1}]},
    ], "x_label": "Metric", "y_label": "Score"})
    ax = captured["fig"].axes[0]
    assert ax.yaxis_inverted()
    assert ax.get_xlabel() == "Score" and ax.get_ylabel() == "Metric"
    assert [t.get_text() for t in ax.get_yticklabels()] == ["m1", "m2"]


# ---- one colour for a one-series bar chart ----------------------------------------------------------------------

def _bar_facecolors(ax):
    import matplotlib.colors as mcolors
    return [mcolors.to_hex(p.get_facecolor()) for p in ax.patches]


def _data(n=4):
    return [{"label": f"m{i}", "value": i + 1} for i in range(n)]


def test_unstyled_one_series_bars_share_one_colour(monkeypatch):
    for fn in (builders.build_bar_chart_bytes, builders.build_barh_chart_bytes):
        captured = _capture(monkeypatch)
        fn({"data": _data()})
        assert len(set(_bar_facecolors(captured["fig"].axes[0]))) == 1, fn.__name__


def test_an_explicit_multi_colour_palette_still_varies_per_bar(monkeypatch):
    palette = ["#111111", "#222222", "#333333", "#444444"]
    for fn in (builders.build_bar_chart_bytes, builders.build_barh_chart_bytes):
        captured = _capture(monkeypatch)
        fn({"data": _data(), "style": {"colors": palette}})
        assert _bar_facecolors(captured["fig"].axes[0]) == palette, fn.__name__


def test_a_one_entry_palette_is_the_bar_colour_and_item_colours_still_win(monkeypatch):
    for fn in (builders.build_bar_chart_bytes, builders.build_barh_chart_bytes):
        captured = _capture(monkeypatch)
        data = _data(3)
        data[1]["color"] = "#abcdef"
        fn({"data": data, "style": {"colors": ["#1a3a8f"]}})
        assert _bar_facecolors(captured["fig"].axes[0]) == ["#1a3a8f", "#abcdef", "#1a3a8f"], fn.__name__


def test_grouped_series_keep_one_colour_per_series(monkeypatch):
    for fn in (builders.build_bar_chart_bytes, builders.build_barh_chart_bytes):
        captured = _capture(monkeypatch)
        fn({"data": [
            {"name": "A", "points": [{"label": "m1", "value": 1}, {"label": "m2", "value": 2}]},
            {"name": "B", "points": [{"label": "m1", "value": 2}, {"label": "m2", "value": 1}]},
        ]})
        assert len(set(_bar_facecolors(captured["fig"].axes[0]))) == 2, fn.__name__


# ---- bar value labels and category tick labels ---------------------------------------------------------------------

def test_value_labels_keep_enough_digits_to_tell_bars_apart():
    from app.services.charts.style import format_value_label
    assert format_value_label(0.15) == "0.15"
    assert format_value_label(0.16) == "0.16", "0.15 and 0.16 used to both read as 0.1 / 0.2"
    assert format_value_label(12.34) == "12.3"
    assert format_value_label(312.4) == "312"
    assert format_value_label(12345.6) == "12,346"
    assert format_value_label(0) == "0"
    assert format_value_label(-0.045) == "-0.045"


def test_column_chart_value_labels_use_them_and_follow_the_tick_text_size(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_bar_chart_bytes({"data": [{"label": "a", "value": 0.15}, {"label": "b", "value": 0.16}], "style": {"tick_fontsize": 16}})
    ax = captured["fig"].axes[0]
    texts = [t for t in ax.texts]
    assert [t.get_text() for t in texts] == ["0.15", "0.16"]
    assert all(t.get_fontsize() == 15 for t in texts)
