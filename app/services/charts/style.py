"""Verbatim port of the shared style helpers from scisketch-utils/app/routes/graphs.py
(PALETTE, darken_color, resolve_palette, apply_prism_style, apply_legend, save_fig_to_bytes,
try_float). Every chart builder in builders.py depends on these — porting them once, exactly,
is what makes a faithful per-builder port possible.
"""
from __future__ import annotations

import colorsys
import contextlib
import contextvars
import io
import logging
import math

import matplotlib
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt

from app.services.fonts.fonts_setup import FONT_MAP

matplotlib.use("Agg")  # non-interactive backend, safe for servers

log = logging.getLogger("scisketch_platform.charts")

PALETTE = [
    "#378ADD", "#E07272", "#7A6F2E", "#C8C83A",
    "#6B6B3A", "#3BAD7A", "#D47AC8", "#E09020",
]


def try_float(val):
    if val is None:
        return 0.0
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return str(val)
        return f
    except (ValueError, TypeError):
        return str(val)


def darken_color(color, factor=0.6):
    """Return a version of the color that is factor times darker."""
    try:
        rgb = mcolors.to_rgb(color)
        h, l, s = colorsys.rgb_to_hls(*rgb)
        l = max(0.0, l * factor)
        return mcolors.to_hex(colorsys.hls_to_rgb(h, l, s))
    except Exception:
        return color


def resolve_palette(style: dict) -> list:
    """Return the color list from style overrides, falling back to the default PALETTE."""
    colors = style.get("colors") if style else None
    if colors and isinstance(colors, list) and len(colors) > 0:
        return colors
    return PALETTE


def apply_prism_style(ax, title, x_label, y_label, style: dict = None):
    """Applies a clean, GraphPad Prism-like aesthetic to an axes object."""
    s = style or {}
    bg_color = s.get("bg_color", "transparent")
    grid_color = s.get("grid_color", "#dddddd")
    show_grid = s.get("show_grid", True)
    title_fontsize = s.get("title_fontsize", 14)
    title_fontweight = s.get("title_fontweight", "bold")
    axis_fontsize = s.get("axis_fontsize", 12)
    axis_fontweight = s.get("axis_fontweight", "normal")
    tick_fontsize = s.get("tick_fontsize", 10)
    text_color = s.get("text_color", "#222222")
    font_family = s.get("font_family", "sans-serif")
    font_family = FONT_MAP.get(font_family.lower(), font_family)
    font_style = s.get("font_style", "normal")

    if bg_color == "transparent":
        ax.set_facecolor("none")
    else:
        ax.set_facecolor(bg_color)
    ax.set_xlabel(x_label, fontsize=axis_fontsize, fontweight=axis_fontweight, color=text_color, family=font_family, style=font_style, labelpad=8)
    ax.set_ylabel(y_label, fontsize=axis_fontsize, fontweight=axis_fontweight, color=text_color, family=font_family, style=font_style, labelpad=8)
    ax.set_title(title, fontsize=title_fontsize, fontweight=title_fontweight, color=text_color, family=font_family, style=font_style, pad=12)

    if show_grid:
        ax.yaxis.grid(True, linestyle="-", color=grid_color, linewidth=0.8)
    else:
        ax.yaxis.grid(False)
    ax.set_axisbelow(True)
    ax.xaxis.grid(False)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#aaaaaa")
    ax.spines["bottom"].set_color("#aaaaaa")
    ax.spines["left"].set_linewidth(1)
    ax.spines["bottom"].set_linewidth(1)

    ax.tick_params(axis="x", direction="out", length=4, color="#aaaaaa", labelcolor=text_color, labelsize=tick_fontsize)
    ax.tick_params(axis="y", direction="out", length=4, color="#aaaaaa", labelcolor=text_color, labelsize=tick_fontsize)

    for label in ax.get_xticklabels():
        label.set_family(font_family)
        label.set_style(font_style)
    for label in ax.get_yticklabels():
        label.set_family(font_family)
        label.set_style(font_style)


def apply_legend(ax, style: dict = None):
    """Applies custom legend styling and positioning to an axes object.

    Supports inside and outside placements in a 3x3 layout.
    """
    if not style:
        try:
            ax.legend(loc="best")
        except Exception:
            pass
        return

    legend_pos = style.get("legendPosition") or style.get("legend_position") or "best"

    if legend_pos == "inside_top":
        legend_pos = "inside_top_center"
    elif legend_pos == "inside_bottom":
        legend_pos = "inside_bottom_center"
    elif legend_pos == "inside_left":
        legend_pos = "inside_center_left"
    elif legend_pos == "inside_right":
        legend_pos = "inside_center_right"
    elif legend_pos == "outside_top":
        legend_pos = "outside_top_center"
    elif legend_pos == "outside_bottom":
        legend_pos = "outside_bottom_center"
    elif legend_pos == "outside_left":
        legend_pos = "outside_center_left"
    elif legend_pos == "outside_right":
        legend_pos = "outside_center_right"

    if legend_pos == "none":
        legend = ax.get_legend()
        if legend:
            legend.remove()
        return

    loc = "best"
    bbox_to_anchor = None

    if legend_pos == "best":
        loc = "best"
    elif legend_pos == "inside_top_left":
        loc = "upper left"
    elif legend_pos == "inside_top_center":
        loc = "upper center"
    elif legend_pos == "inside_top_right":
        loc = "upper right"
    elif legend_pos == "inside_center_left":
        loc = "center left"
    elif legend_pos == "inside_center":
        loc = "center"
    elif legend_pos == "inside_center_right":
        loc = "center right"
    elif legend_pos == "inside_bottom_left":
        loc = "lower left"
    elif legend_pos == "inside_bottom_center":
        loc = "lower center"
    elif legend_pos == "inside_bottom_right":
        loc = "lower right"
    elif legend_pos == "outside_top_left":
        loc = "lower left"
        bbox_to_anchor = (0.0, 1.02)
    elif legend_pos == "outside_top_center":
        loc = "lower center"
        bbox_to_anchor = (0.5, 1.02)
    elif legend_pos == "outside_top_right":
        loc = "lower right"
        bbox_to_anchor = (1.0, 1.02)
    elif legend_pos == "outside_center_left":
        loc = "center right"
        bbox_to_anchor = (-0.02, 0.5)
    elif legend_pos == "outside_center_right":
        loc = "center left"
        bbox_to_anchor = (1.02, 0.5)
    elif legend_pos == "outside_bottom_left":
        loc = "upper left"
        bbox_to_anchor = (0.0, -0.18)
    elif legend_pos == "outside_bottom_center":
        loc = "upper center"
        bbox_to_anchor = (0.5, -0.18)
    elif legend_pos == "outside_bottom_right":
        loc = "upper right"
        bbox_to_anchor = (1.0, -0.18)

    try:
        if bbox_to_anchor:
            legend = ax.legend(loc=loc, bbox_to_anchor=bbox_to_anchor, borderaxespad=0.0)
        else:
            legend = ax.legend(loc=loc)

        if legend:
            font_family = style.get("font_family", "sans-serif")
            font_family = FONT_MAP.get(font_family.lower(), font_family)
            font_style = style.get("font_style", "normal")
            text_color = style.get("text_color", "#222222")

            for text in legend.get_texts():
                text.set_family(font_family)
                text.set_style(font_style)
                text.set_color(text_color)
    except Exception as e:
        log.warning("Failed to apply custom legend styling: %s", e)


# Output resolution of the PNG every chart builder produces. All 25 builders end in
# save_fig_to_bytes, so reading the dpi from a ContextVar here changes the resolution of every
# chart type without touching any builder. Default 150 = the historical behavior, so every
# existing caller is unaffected. Set (and always reset) only through `render_dpi_override`.
#
# Pixels scale linearly with dpi because figure sizes are in inches and text sizes are in
# points: a chart rendered at 300 dpi is the same layout as at 150, with twice the pixels, drawn
# from the data (sharp text and lines), not a resized raster.
DEFAULT_RENDER_DPI = 150
_render_dpi: contextvars.ContextVar[int] = contextvars.ContextVar("render_dpi", default=DEFAULT_RENDER_DPI)


@contextlib.contextmanager
def render_dpi_override(dpi: int):
    """Renders every chart built inside the `with` block at `dpi`. Scoped to the current context
    (one request / one thread), so concurrent requests with different dpi never interfere."""
    token = _render_dpi.set(int(dpi))
    try:
        yield
    finally:
        _render_dpi.reset(token)


def current_render_dpi() -> int:
    """The dpi charts built in this context are saved at (150 unless inside `render_dpi_override`)."""
    return _render_dpi.get()


def save_fig_to_bytes(fig, fmt="png", bg_color="transparent") -> bytes:
    buf = io.BytesIO()
    dpi = _render_dpi.get()
    if bg_color == "transparent":
        fig.patch.set_facecolor("none")
        fig.savefig(buf, format=fmt, bbox_inches="tight", facecolor="none", edgecolor="none", transparent=False, dpi=dpi)
    else:
        fig.savefig(buf, format=fmt, bbox_inches="tight", facecolor=bg_color, dpi=dpi)
    plt.close(fig)
    buf.seek(0)
    return buf.read()
