"""Chart fonts: Arial-compatible Arimo is the default, bundled fonts are registered, and glyphs the bundled Latin
subsets lack (Greek letters, >= <=) fall back to a font that has them instead of drawing empty boxes."""
from __future__ import annotations

import logging
import warnings

import matplotlib

matplotlib.use("Agg")

from matplotlib import font_manager  # noqa: E402

from app.services.charts import builders  # noqa: E402
from app.services.fonts import fonts_setup  # noqa: E402
from app.services.fonts.fonts_setup import resolve_font_family, setup_fonts  # noqa: E402

setup_fonts()


def _capture(monkeypatch):
    captured = {}

    def fake_save(fig, fmt, bg):
        captured["fig"] = fig
        return b"png"

    monkeypatch.setattr(builders, "save_fig_to_bytes", fake_save)
    return captured


def test_the_bundled_fonts_are_registered_at_startup():
    families = {f.name for f in font_manager.fontManager.ttflist}
    assert {"Arimo", "Roboto"} <= families, "without setup_fonts() the editor's font names are unknown and every chart is DejaVu Sans"
    path = font_manager.findfont(font_manager.FontProperties(family=["Arimo"]), fallback_to_default=False)
    assert path.endswith("Arimo-normal-400.ttf")


def test_the_default_is_arial_compatible_arimo_with_glyph_fallbacks():
    for no_choice in (None, "", "sans-serif", "Sans-Serif"):
        stack = resolve_font_family(no_choice)
        assert stack[0] == "Arimo", no_choice
        assert stack[-1] == "DejaVu Sans", "DejaVu Sans is always available and has Greek and maths symbols"
    assert matplotlib.rcParams["font.family"][0] == "Arimo", "text a chart does not give a family to uses it too"


def test_named_fonts_keep_their_choice_and_the_same_fallbacks():
    assert resolve_font_family("Helvetica")[0] == "Arimo"
    assert resolve_font_family("arial")[0] == "Arimo"
    assert resolve_font_family("Roboto")[0] == "Roboto"
    assert resolve_font_family("DejaVu Sans")[0] == "DejaVu Sans"
    assert resolve_font_family("serif") == "serif"
    assert resolve_font_family("monospace") == "monospace"


def test_a_font_that_is_not_installed_is_dropped_not_requested():
    stack = resolve_font_family("Definitely Not A Font")
    assert "Definitely Not A Font" not in stack and stack[-1] == "DejaVu Sans"


def test_setup_is_repeatable():
    before = len(font_manager.fontManager.ttflist)
    setup_fonts()
    setup_fonts()
    assert len(font_manager.fontManager.ttflist) <= before + 2 * len(fonts_setup.FONT_FAMILIES) * 4


def test_chart_text_uses_the_default_and_greek_does_not_draw_boxes(monkeypatch, caplog):
    captured = _capture(monkeypatch)
    with warnings.catch_warnings(record=True) as caught, caplog.at_level(logging.WARNING):
        warnings.simplefilter("always")
        builders.build_bar_chart_bytes({
            "data": [{"label": "Pearson Δctrl", "value": 0.15}, {"label": "α ≥ 2 µM", "value": 0.2}],
            "title": "Δ response, β ≤ 0.05", "x_label": "Metric σ", "y_label": "Mean DRF",
        })
        captured["fig"].canvas.draw()          # glyph lookup happens when text is drawn
    ax = captured["fig"].axes[0]
    assert ax.title.get_fontfamily()[0] == "Arimo"
    assert ax.xaxis.label.get_fontfamily()[0] == "Arimo"
    assert all(t.get_fontfamily()[0] == "Arimo" for t in ax.texts), "the value labels above the bars too"
    missing = [str(w.message) for w in caught if "missing from font" in str(w.message)]
    missing += [r.getMessage() for r in caplog.records if "missing from font" in r.getMessage()]
    assert not missing, missing


def test_an_explicit_font_choice_applies_to_every_text_item(monkeypatch):
    captured = _capture(monkeypatch)
    builders.build_bar_chart_bytes({"data": [{"label": "a", "value": 1}], "style": {"font_family": "Roboto"}})
    ax = captured["fig"].axes[0]
    assert ax.title.get_fontfamily()[0] == "Roboto"
    assert [t.get_fontfamily()[0] for t in ax.texts] == ["Roboto"]
