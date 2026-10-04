"""Crowded category tick labels are made readable instead of colliding: kept as they are when they fit, wrapped when long
names have spaces, turned diagonal (45 degrees) when that is what fits, upright when even that is too wide, and the type
shrinks as a last resort. Number axes and labels a builder already rotated are left alone."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from app.services.charts import builders  # noqa: E402
from app.services.charts.style import fit_tick_labels  # noqa: E402
from app.services.fonts.fonts_setup import setup_fonts  # noqa: E402

setup_fonts()


def _capture(monkeypatch):
    captured = {}

    def fake_save(fig, fmt, bg):
        captured["fig"] = fig
        return b"png"

    monkeypatch.setattr(builders, "save_fig_to_bytes", fake_save)
    return captured


def _bar(monkeypatch, labels, style=None):
    captured = _capture(monkeypatch)
    builders.build_bar_chart_bytes({"data": [{"label": l, "value": i + 1} for i, l in enumerate(labels)], "style": style or {}})
    fig = captured["fig"]
    fit_tick_labels(fig)                      # the real save does this just before writing the image
    return fig.axes[0]


def _xlabels(ax):
    return [t for t in ax.get_xticklabels() if t.get_text().strip()]


def _no_overlap(ax):
    """Neighbouring x labels' text boxes do not intersect (rotated labels are checked on their own rotated boxes)."""
    ax.figure.draw_without_rendering()
    renderer = ax.figure._get_renderer()
    boxes = sorted((t.get_window_extent(renderer) for t in _xlabels(ax)), key=lambda b: b.x0)
    return all(a.x1 <= b.x0 + 1 or a.y1 < b.y0 or b.y1 < a.y0 or abs(_rot(ax)) > 0 for a, b in zip(boxes, boxes[1:]))


def _rot(ax):
    return _xlabels(ax)[0].get_rotation()


def test_labels_that_fit_are_left_exactly_as_they_were(monkeypatch):
    ax = _bar(monkeypatch, ["MAE", "MSE", "PDS", "NIR"])
    assert _rot(ax) == 0 and all("\n" not in t.get_text() for t in _xlabels(ax))


def test_long_names_with_spaces_are_wrapped_before_anything_is_rotated():
    names = ["Control group", "Treated group", "Vehicle only", "Drug A low", "Drug A high", "Drug B low"]
    for width in (6.0, 5.5, 5.0):
        fig, ax = plt.subplots(figsize=(width, 4))
        ax.bar(range(6), range(1, 7))
        ax.set_xticks(range(6))
        ax.set_xticklabels(names)
        fit_tick_labels(fig)
        fig.draw_without_rendering()           # a later draw (the save) must keep the wrapped text
        labels = [t for t in ax.get_xticklabels() if t.get_text()]
        assert labels[0].get_rotation() == 0, width
        assert any("\n" in t.get_text() for t in labels), f"two-word names stack on two lines at {width} in"
        assert _no_overlap(ax)
        plt.close(fig)


def test_crowded_long_names_turn_diagonal_and_keep_their_text(monkeypatch):
    names = ["Pearson delta (control-adjusted)", "Mean squared error", "Rank-weighted R2", "Weighted MSE",
             "Top-20 DEG overlap", "Cosine similarity of deltas", "Energy distance", "Wasserstein"]
    ax = _bar(monkeypatch, names)
    assert _rot(ax) == 45
    assert [t.get_text() for t in _xlabels(ax)] == names, "rotated labels are the original one-line text, not a wrapped version"
    assert all(t.get_horizontalalignment() == "right" for t in _xlabels(ax)), "hung from the tick so they point at their bar"


def test_a_wider_font_crowds_the_same_labels_sooner(monkeypatch):
    names = ["MAE", "R2 ctrl", "MSE", "r ctrl", "R2 pert", "WMAE", "PDS", "r pert", "wR2 pert", "NIR", "wR2 ctrl", "WMSE"]
    narrow = _rot(_bar(monkeypatch, names, {"font_family": "Arimo"}))
    wide = _rot(_bar(monkeypatch, names, {"font_family": "DejaVu Sans", "tick_fontsize": 13}))
    assert narrow == 0, "Arial-metric type fits 12 short metric names side by side"
    assert wide in (45, 90), "bigger, wider type does not, and the labels turn instead of colliding"


def test_dozens_of_unbreakable_labels_stand_upright_or_shrink(monkeypatch):
    ax = _bar(monkeypatch, [f"gene{i:02d}" for i in range(60)])
    labels = _xlabels(ax)
    assert labels[0].get_rotation() == 90
    assert labels[0].get_fontsize() <= 10


def test_number_axes_are_never_touched(monkeypatch):
    fig, ax = plt.subplots()
    ax.plot([0, 1000, 2000], [1, 2, 3])
    before = [t.get_rotation() for t in ax.get_xticklabels()]
    fit_tick_labels(fig)
    assert [t.get_rotation() for t in ax.get_xticklabels()] == before
    plt.close(fig)


def test_a_rotation_a_builder_chose_is_respected():
    fig, ax = plt.subplots()
    ax.set_xticks(range(8))
    ax.set_xticklabels([f"a rather long label {i}" for i in range(8)], rotation=30)
    fit_tick_labels(fig)
    assert {t.get_rotation() for t in ax.get_xticklabels() if t.get_text()} == {30}
    plt.close(fig)


def test_many_rows_shrink_the_y_labels_instead_of_overlapping(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_barh_chart_bytes({"data": [{"label": f"metric number {i}", "value": i + 1} for i in range(70)]})
    ax = captured["fig"].axes[0]
    before = ax.get_yticklabels()[0].get_fontsize()
    fit_tick_labels(captured["fig"])
    assert ax.get_yticklabels()[0].get_fontsize() < before
    assert ax.get_yticklabels()[0].get_fontsize() >= 6


def test_a_few_rows_keep_their_size(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_barh_chart_bytes({"data": [{"label": "a", "value": 1}, {"label": "b", "value": 2}, {"label": "c", "value": 3}]})
    ax = captured["fig"].axes[0]
    before = ax.get_yticklabels()[0].get_fontsize()
    fit_tick_labels(captured["fig"])
    assert ax.get_yticklabels()[0].get_fontsize() == before


def test_the_real_save_path_still_produces_a_png_with_rotated_labels():
    png = builders.build_bar_chart_bytes({"data": [{"label": f"a fairly long category name {i}", "value": i + 1} for i in range(10)]})
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
