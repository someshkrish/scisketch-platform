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

from app.services.fonts.fonts_setup import resolve_font_family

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


# ---- palettes that grow with the chart ----------------------------------------------------------------------------------
#
# A theme is only a handful of colours (the editor's palettes have five). A chart with 13 series used to take
# palette[i % 5], so colours repeated and the legend showed identical swatches. `resolve_palette(style, n)` now returns
# exactly `n` DISTINCT colours: the theme's own colours while they are enough, otherwise colours interpolated through the
# theme in OKLab (a perceptual space, so the steps look even). A theme that is a light-to-dark ramp of one hue (a "mono"
# theme) is spread evenly over the ramp for any n, so 3 series get dark, mid and light rather than three dark shades.

def _srgb_to_oklab(color):
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in mcolors.to_rgb(color))
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = l ** (1 / 3), m ** (1 / 3), s ** (1 / 3)
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def _oklab_to_hex(lab):
    L, a, b = lab
    l_, m_, s_ = L + 0.3963377774 * a + 0.2158037573 * b, L - 0.1055613458 * a - 0.0638541728 * b, L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    rgb = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
           -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    enc = [max(0.0, min(1.0, 12.92 * c if c <= 0.0031308 else 1.055 * (max(c, 0.0) ** (1 / 2.4)) - 0.055)) for c in rgb]
    return mcolors.to_hex(enc).upper()


def _is_ramp(labs):
    """True when the colours run steadily light-to-dark (or dark-to-light): a sequential / mono theme."""
    steps = [b[0] - a[0] for a, b in zip(labs, labs[1:])]
    return len(steps) >= 1 and (all(d > 0.02 for d in steps) or all(d < -0.02 for d in steps))


def _along(labs, n):
    """n colours evenly spaced along the path through `labs` (straight lines in OKLab between neighbours)."""
    if n == 1:
        return [labs[0]]
    out = []
    for k in range(n):
        u = k * (len(labs) - 1) / (n - 1)
        i = min(int(u), len(labs) - 2)
        f = u - i
        a, b = labs[i], labs[i + 1]
        out.append(tuple(a[j] + (b[j] - a[j]) * f for j in range(3)))
    return out


def _shades(lab, n):
    """n shades of one colour: the colour itself at the dark end, lighter and paler towards the other."""
    L, a, b = lab
    if n == 1:
        return [lab]
    top = max(L, 0.45)
    out = []
    for k in range(n):
        t = k / (n - 1)
        li = top + (0.9 - top) * t
        scale = 1.0 - 0.65 * t                       # lighter tints are less saturated
        out.append((li, a * scale, b * scale))
    return out


def expand_palette(colors, n):
    """`n` distinct colours from a theme's colours (see the note above). `n` <= len(colors) of a categorical theme returns
    its own first n colours unchanged."""
    base = []
    for c in colors or []:
        try:
            mcolors.to_rgb(c)
            base.append(c)
        except (ValueError, TypeError):
            continue
    if not base:
        base = list(PALETTE)
    if not n or n < 1:
        return base
    labs = [_srgb_to_oklab(c) for c in base]
    if len(base) == 1:
        return [base[0]] + [_oklab_to_hex(l) for l in _shades(labs[0], n)[1:]] if n > 1 else base[:]
    if _is_ramp(labs):
        return [base[0]] + [_oklab_to_hex(l) for l in _along(labs, n)[1:-1]] + [base[-1]] if n > 1 else [base[0]]
    if n <= len(base):
        return base[:n]
    return [base[0]] + [_oklab_to_hex(l) for l in _along(labs, n)[1:-1]] + [base[-1]]


def resolve_palette(style: dict, n: int = None) -> list:
    """The colour list from style overrides (falling back to the default PALETTE). Given `n`, exactly n distinct colours,
    expanded from the theme if it has fewer (see `expand_palette`); without `n` the theme's own list, as before."""
    colors = style.get("colors") if style else None
    base = colors if colors and isinstance(colors, list) and len(colors) > 0 else PALETTE
    return expand_palette(base, n) if n else base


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
    font_family = resolve_font_family(s.get("font_family"))
    font_style = s.get("font_style", "normal")

    if bg_color == "transparent":
        ax.set_facecolor("none")
    else:
        ax.set_facecolor(bg_color)
    ax.set_xlabel(x_label, fontsize=axis_fontsize, fontweight=axis_fontweight, color=text_color, family=font_family, style=font_style, labelpad=8)
    ax.set_ylabel(y_label, fontsize=axis_fontsize, fontweight=axis_fontweight, color=text_color, family=font_family, style=font_style, labelpad=8)
    set_chart_title(ax, title, fontsize=title_fontsize, fontweight=title_fontweight, color=text_color, family=font_family, style=font_style, pad=12)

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


def format_value_label(value: float) -> str:
    """A bar's value label with enough digits to tell neighbours apart: three significant figures, thousands
    separators for large numbers (0.15 -> "0.15", 12.34 -> "12.3", 312 -> "312", 12345 -> "12,345")."""
    if value == 0:
        return "0"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:.3g}"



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
            font_family = resolve_font_family(style.get("font_family"))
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


# ---- drawn for a placement ---------------------------------------------------------------------------------------------
# A chart is drawn on a figure of a fixed size in inches (about 9 x 5.5) with text in points, then the picture is scaled to wherever it is placed. On a
# slide that scales the text down with it (10 pt ticks on a 540 px wide placement come out ~6 px). Drawing the figure AT the placed size instead
# (inches = placed px / 96) keeps text at its real point size: 1 pt = 1.33 px on a 96 dpi slide. Set only through `figure_override`; every builder
# reads its figure size through `fig_size`, so no builder needs to know. Unset = the builders' own sizes, so existing callers are unaffected.
_MIN_FIG_IN = 2.0
_MAX_FIG_IN = 20.0
_fig_override: contextvars.ContextVar[tuple[float | None, float | None]] = contextvars.ContextVar("fig_override", default=(None, None))
_show_title: contextvars.ContextVar[bool] = contextvars.ContextVar("show_title", default=True)


@contextlib.contextmanager
def figure_override(width_in: float | None = None, height_in: float | None = None, show_title: bool = True):
    """Draws every chart built inside the block on a `width_in` x `height_in` inch figure (either may be None: a lone width keeps the builder's own
    proportions), without a title if `show_title` is False. Scoped to the current context, like `render_dpi_override`."""
    t1 = _fig_override.set((width_in, height_in))
    t2 = _show_title.set(bool(show_title))
    try:
        yield
    finally:
        _show_title.reset(t2)
        _fig_override.reset(t1)


def fig_size(default: tuple[float, float]) -> tuple[float, float]:
    """The figure size a builder should use: its own `default` (inches) unless inside `figure_override`."""
    w, h = _fig_override.get()
    dw, dh = default
    if w is None and h is None:
        return default
    if w is None:
        w = dw * h / dh
    if h is None:
        h = dh * w / dw
    clamp = lambda v: max(_MIN_FIG_IN, min(_MAX_FIG_IN, float(v)))  # noqa: E731
    return (clamp(w), clamp(h))


def title_visible() -> bool:
    """False while a chart is being drawn without a title (inside `figure_override(show_title=False)`)."""
    return _show_title.get()


def set_chart_title(ax, title, **kwargs):
    """`ax.set_title`, unless the chart is being drawn without a title (inside `figure_override(show_title=False)`)."""
    if _show_title.get():
        ax.set_title(title, **kwargs)


# ---- crowded tick labels ---------------------------------------------------------------------------------------------

_MIN_TICK_FONT = 6


def _axis_ticks(axis):
    """(tick, label text object, position in display pixels along the axis) for each visible, non-empty major label."""
    ax = axis.axes
    rows = []
    lo, hi = sorted(ax.get_xlim() if axis is ax.xaxis else ax.get_ylim())
    for tick in axis.get_major_ticks():
        label = tick.label1
        loc = tick.get_loc()
        if not label.get_visible() or not label.get_text().strip() or not (lo <= loc <= hi):
            continue
        point = ax.transData.transform((loc, 0) if axis is ax.xaxis else (0, loc))
        rows.append((tick, label, point[0] if axis is ax.xaxis else point[1]))
    return sorted(rows, key=lambda r: r[2])


def _pitch(rows):
    positions = [r[2] for r in rows]
    gaps = [b - a for a, b in zip(positions, positions[1:]) if b - a > 0.5]
    return min(gaps) if gaps else None


def _extent(label, renderer):
    box = label.get_window_extent(renderer)
    return box.width, box.height


def _fit_x_labels(ax, renderer):
    """Crowded category labels on the x axis: keep them if they fit; else wrap long names onto a few lines; else turn them
    45 degrees; else stand them upright; as a last resort shrink the type. Labels a builder already rotated are left alone.

    Wrapping goes through `set_xticklabels` (the axis formatter), because matplotlib re-applies the formatter's text to
    every tick label on each draw: text set directly on a label object would be lost when the chart is saved. Rotation,
    alignment and font size live on the label objects and do persist."""
    import textwrap
    rows = _axis_ticks(ax.xaxis)
    if len(rows) < 2:
        return
    if any(abs(r[1].get_rotation()) > 0.1 for r in rows):
        return
    pitch = _pitch(rows)
    if not pitch:
        return
    originals = [r[1].get_text() for r in rows]

    def measure():
        wh = [_extent(r[1], renderer) for r in _axis_ticks(ax.xaxis)]
        return max(w for w, _ in wh), max(h for _, h in wh)

    max_w, h = measure()
    pad = 0.35 * h                                       # breathing room between neighbours
    if max_w + pad <= pitch:
        return                                           # fits as it is

    # wrap long names (only when some name has a space to break at, and every tick has a label we can rewrite)
    all_texts = [t.get_text() for t in ax.get_xticklabels()]
    if any(" " in t.strip() for t in originals) and len(all_texts) == len(ax.get_xticks()):
        avg_char = sum(_extent(r[1], renderer)[0] / max(len(t), 1) for r, t in zip(rows, originals)) / len(rows)
        start = max(6, int((pitch - pad) / max(avg_char, 1)))
        for chars in range(start, 5, -1):                # the estimate can be a little generous: narrow it until it fits
            ax.set_xticklabels(["\n".join(textwrap.wrap(t, width=chars, break_long_words=False)) or t for t in all_texts])
            wrapped_w, _ = measure()
            lines = max(r[1].get_text().count("\n") + 1 for r in _axis_ticks(ax.xaxis))
            if lines > 3:
                break
            if wrapped_w + pad <= pitch:
                return
        ax.set_xticklabels(all_texts)                    # did not help: back to one line each

    labels = [r[1] for r in _axis_ticks(ax.xaxis)]
    for angle, need in ((45, 1.5 * h), (90, 1.25 * h)):
        if need <= pitch:
            for l in labels:
                l.set_rotation(angle)
                l.set_rotation_mode("anchor")
                l.set_horizontalalignment("right" if angle == 45 else "center")
            return
    # too many labels even for upright text: shrink the type until it fits
    size = labels[0].get_fontsize()
    start = size
    while size > _MIN_TICK_FONT and 1.25 * h * (size / start) > pitch:
        size -= 1
    for l in labels:
        l.set_rotation(90)
        l.set_rotation_mode("anchor")
        l.set_horizontalalignment("center")
        l.set_fontsize(size)


def _fit_y_labels(ax, renderer):
    """Crowded category labels on the y axis (many rows): rotating cannot help a horizontal label, so the type shrinks
    step by step until neighbours stop touching (never below 6 pt)."""
    rows = _axis_ticks(ax.yaxis)
    if len(rows) < 2:
        return
    labels = [r[1] for r in rows]
    if any(abs(l.get_rotation()) > 0.1 for l in labels):
        return
    pitch = _pitch(rows)
    if not pitch:
        return
    size = labels[0].get_fontsize()
    while size > _MIN_TICK_FONT:
        h = max(_extent(l, renderer)[1] for l in labels)
        if h * 1.1 <= pitch:
            break
        size -= 1
        for l in labels:
            l.set_fontsize(size)


def fit_tick_labels(fig) -> None:
    """Makes crowded tick labels readable instead of letting them collide (see `_fit_x_labels`, `_fit_y_labels`). Only
    category axes are touched (labels set with set_xticks / set_yticks); number axes are left to matplotlib's own
    locator. Runs on a layout-only draw, so it adds no rasterising cost."""
    from matplotlib.ticker import FixedLocator
    try:
        fig.draw_without_rendering()
        renderer = fig._get_renderer()
        for ax in fig.axes:
            if ax.name != "rectilinear":
                continue
            if isinstance(ax.xaxis.get_major_locator(), FixedLocator):
                _fit_x_labels(ax, renderer)
            if isinstance(ax.yaxis.get_major_locator(), FixedLocator):
                _fit_y_labels(ax, renderer)
    except Exception:
        # Never fail a chart over cosmetics: draw the labels as the builder set them.
        pass



def save_fig_to_bytes(fig, fmt="png", bg_color="transparent") -> bytes:
    fit_tick_labels(fig)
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
