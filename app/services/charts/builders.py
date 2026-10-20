"""Chart builder functions — one per chart type, a near-verbatim port of the corresponding
`build_X_chart_bytes` function in scisketch-utils/app/routes/graphs.py.

This is a faithful behavioral port, not a rewrite: figure sizes, color defaults, sorting and
grouping logic, and error-handling branches are copied as-is from the original. The only
changes from the original are import paths — shared style helpers (PALETTE, try_float,
darken_color, resolve_palette, apply_prism_style, apply_legend, save_fig_to_bytes) now live in
app.services.charts.style, and FONT_MAP now lives in app.services.fonts.fonts_setup — plus
dropping the Flask/S3/uuid route-handling code, which belongs to app/routers/charts.py and
app/services/storage/* in this service instead.
"""
from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")  # non-interactive backend, safe for servers; no-ops if already set
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
import mpltern  # noqa: F401 - side-effect import, registers the ternary projection
import numpy as np
import pandas as pd
import seaborn as sns
from lifelines import KaplanMeierFitter

from app.services.charts.style import (
    PALETTE,  # noqa: F401 - re-exported for parity with graphs.py's module surface
    apply_legend,
    apply_prism_style,
    current_render_dpi,
    darken_color,
    fig_size,
    format_value_label,
    resolve_palette,
    save_fig_to_bytes,
    set_chart_title,
    title_visible,
    try_float,
)
from app.services.fonts.fonts_setup import resolve_font_family, setup_fonts

# Register the bundled chart fonts (Arimo, Roboto, Source Code Pro) and make Arial-compatible Arimo the default for every chart. Without this the
# font names the editor offers are not known to matplotlib and every chart falls back to DejaVu Sans. Done when this module first loads (on the
# first chart request), not at service startup, so slide/export rendering does not carry matplotlib in memory.
setup_fonts()

# ── Chart builders ─────────────────────────────────────────────────


def _n_series(data) -> int:
    """How many series a bar/line/scatter payload draws (a flat list is one series), i.e. how many colours it needs."""
    return len(data) if data and isinstance(data[0], dict) and "points" in data[0] else 1


def build_bar_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Bar Chart")
    x_label = req_data.get("x_label", "Category")
    y_label = req_data.get("y_label", "Value")
    bar_width = req_data.get("bar_width", 0.65)
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    fig, ax = plt.subplots(figsize=fig_size((9, 5.5)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_label, y_label, style)

    # Detect multi-series (grouped bar) vs flat data
    is_series = data and isinstance(data[0], dict) and "points" in data[0]

    if is_series:
        # Grouped bar chart: one distinct colour per series, however many there are
        palette = resolve_palette(style, len(data))
        all_labels = list(dict.fromkeys(
            pt.get("label", "") for s in data for pt in s.get("points", [])
        ))

        # Check if all labels can be converted to float to sort them numerically
        is_numeric = True
        numeric_positions = []
        for lbl in all_labels:
            try:
                numeric_positions.append(float(lbl))
            except (ValueError, TypeError):
                is_numeric = False
                break

        if is_numeric:
            # Sort labels based on their numeric value
            sorted_pairs = sorted(zip(numeric_positions, all_labels), key=lambda x: x[0])
            all_labels = [x[1] for x in sorted_pairs]

        x_pos = np.arange(len(all_labels))
        n_series = len(data)
        total_width = bar_width
        w = total_width / n_series
        offsets = np.linspace(-(total_width - w) / 2, (total_width - w) / 2, n_series)

        for i, series in enumerate(data):
            pts = {pt.get("label"): float(pt.get("value") or 0) for pt in series.get("points", [])}
            vals = [pts.get(lbl, 0) for lbl in all_labels]
            color = palette[i % len(palette)]
            ax.bar(x_pos + offsets[i], vals, width=w, color=color,
                   edgecolor="white", linewidth=0.8, label=series.get("name", f"S{i+1}"))
        ax.set_xticks(x_pos)
        ax.set_xticklabels(all_labels)
        apply_legend(ax, style)
    else:
        # Flat single series
        labels = [str(item.get("label", "")) for item in data]
        values = [float(item.get("value") or 0) for item in data]
        # One series: every bar is a row of the same measurement, so unless a multi-colour palette was chosen
        # explicitly (style.colors with 2+ entries) they share one colour. An item's own "color" still wins.
        single_colour = len(style.get("colors") or []) <= 1
        palette = resolve_palette(style, len(data))      # one distinct colour per bar when bars are coloured individually
        colors = [item.get("color") or (palette[0] if single_colour else palette[i % len(palette)]) for i, item in enumerate(data)]

        # Check if all labels can be converted to float to sort them numerically
        is_numeric = True
        numeric_positions = []
        for lbl in labels:
            try:
                numeric_positions.append(float(lbl))
            except (ValueError, TypeError):
                is_numeric = False
                break

        if is_numeric:
            # Sort numerically
            sorted_triplets = sorted(zip(numeric_positions, labels, values, colors), key=lambda x: x[0])
            labels = [x[1] for x in sorted_triplets]
            values = [x[2] for x in sorted_triplets]
            colors = [x[3] for x in sorted_triplets]

        x_pos = np.arange(len(labels))
        bars = ax.bar(x_pos, values, width=bar_width, color=colors, edgecolor="white", linewidth=1.2)
        if values:
            max_val = max(values)
            for bar, value in zip(bars, values):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max_val * 0.01,
                        format_value_label(value), ha="center", va="bottom", fontsize=max(int(style.get("tick_fontsize", 10)) - 1, 6),
                        color="#222222", fontweight="bold", family=resolve_font_family(style.get("font_family")))
        ax.set_xticks(x_pos)
        ax.set_xticklabels(labels)

    return save_fig_to_bytes(fig, fmt, bg)


def build_line_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Line Chart")
    x_label = req_data.get("x_label", "X Axis")
    y_label = req_data.get("y_label", "Y Axis")
    style = req_data.get("style") or {}
    palette = resolve_palette(style, _n_series(data))
    bg = style.get("bg_color", "transparent")
    graph_type = req_data.get("graphType")

    fig, ax = plt.subplots(figsize=fig_size((8.5, 5.25)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_label, y_label, style)

    if graph_type == "mean_line":
        all_categories = []
        is_series = data and isinstance(data[0], dict) and "points" in data[0]
        if is_series:
            for series in data:
                for p in series.get("points", []):
                    cat = str(p.get("x") if p.get("x") is not None else p.get("label", ""))
                    if cat not in all_categories and cat.lower() not in ('undefined', 'none', ''):
                        all_categories.append(cat)
        else:
            for item in data:
                cat = str(item.get("x") if item.get("x") is not None else item.get("label", ""))
                if cat not in all_categories and cat.lower() not in ('undefined', 'none', ''):
                    all_categories.append(cat)

        try:
            sorted_categories = sorted(all_categories, key=float)
            all_categories = sorted_categories
        except (ValueError, TypeError):
            all_categories = sorted(all_categories)

        def plot_mean_line_series(points_list, color, label=None, series_idx=0, n_series=1):
            valid_points = []
            for p in points_list:
                cat = str(p.get("x") if p.get("x") is not None else p.get("label", ""))
                y_val = p.get("y") if p.get("y") is not None else p.get("value", "")
                if cat.lower() in ('undefined', 'none', '') or y_val is None or str(y_val).lower() in ('undefined', 'none', ''):
                    continue
                valid_points.append(p)

            x_indices = [all_categories.index(str(p.get("x") if p.get("x") is not None else p.get("label", ""))) for p in valid_points]
            y_vals = [float(p.get("y") or p.get("value") or 0) for p in valid_points]

            offset = 0.0
            if n_series > 1:
                offsets = np.linspace(-0.15, 0.15, n_series)
                offset = offsets[series_idx]

            x_plot = [idx + offset for idx in x_indices]

            ax.scatter(x_plot, y_vals, facecolors='white', edgecolors=color, linewidths=1.5, s=40, zorder=4, label=label)

            from collections import defaultdict
            cat_to_y = defaultdict(list)
            for idx, val in zip(x_indices, y_vals):
                cat_to_y[idx].append(val)

            for idx, vals in cat_to_y.items():
                mean_val = sum(vals) / len(vals)
                ax.hlines(y=mean_val, xmin=idx + offset - 0.2, xmax=idx + offset + 0.2, colors=color, linewidths=3, zorder=3)

        if is_series:
            n_series = len(data)
            for i, series in enumerate(data):
                label = series.get("name", f"Series {i+1}")
                points = series.get("points", [])
                color = series.get("color") or palette[i % len(palette)]
                plot_mean_line_series(points, color, label=label, series_idx=i, n_series=n_series)
            apply_legend(ax, style)
        else:
            color = palette[0]
            plot_mean_line_series(data, color, series_idx=0, n_series=1)

        if all_categories:
            ax.set_xticks(range(len(all_categories)))
            ax.set_xticklabels(all_categories)
            ax.set_xlim(-0.5, len(all_categories) - 0.5)

    else:
        if data and isinstance(data[0], dict) and "points" in data[0]:
            for i, series in enumerate(data):
                label = series.get("name", f"Series {i+1}")
                points = series.get("points", [])

                valid_points = []
                for p in points:
                    x_val = p.get("x") if p.get("x") is not None else p.get("label")
                    y_val = p.get("y") if p.get("y") is not None else p.get("value")
                    if x_val is None or y_val is None or str(x_val).lower() in ('undefined', 'none', '') or str(y_val).lower() in ('undefined', 'none', ''):
                        continue
                    valid_points.append(p)

                def get_x_key(p):
                    x_val = p.get("x") if p.get("x") is not None else p.get("label")
                    if x_val is None:
                        x_val = ""
                    try:
                        return (0, float(x_val))
                    except (ValueError, TypeError):
                        return (1, str(x_val))

                sorted_points = sorted(valid_points, key=get_x_key)

                x_raw = [p.get("x") if p.get("x") is not None else (p.get("label") if p.get("label") is not None else "") for p in sorted_points]
                x = []
                for val in x_raw:
                    try:
                        x.append(float(val))
                    except (ValueError, TypeError):
                        x.append(str(val))

                y = [float(p.get("y") or p.get("value") or 0) for p in sorted_points]
                color = series.get("color") or palette[i % len(palette)]
                ax.plot(x, y, marker='o', label=label, color=color, linewidth=2, zorder=4)

                yerr = [float(p.get("yerr") or 0) for p in sorted_points]
                if any(yerr):
                    ax.errorbar(x, y, yerr=yerr, fmt='none', ecolor=color, elinewidth=1.5, capsize=3, zorder=3)
            apply_legend(ax, style)
        else:
            valid_data = []
            for item in data:
                x_val = item.get("x") if item.get("x") is not None else item.get("label")
                y_val = item.get("y") if item.get("y") is not None else item.get("value")
                if x_val is None or y_val is None or str(x_val).lower() in ('undefined', 'none', '') or str(y_val).lower() in ('undefined', 'none', ''):
                    continue
                valid_data.append(item)

            def get_x_key(item):
                x_val = item.get("x") if item.get("x") is not None else item.get("label")
                if x_val is None:
                    x_val = ""
                try:
                    return (0, float(x_val))
                except (ValueError, TypeError):
                    return (1, str(x_val))

            sorted_data = sorted(valid_data, key=get_x_key)

            x_raw = [item.get("x") if item.get("x") is not None else (item.get("label") if item.get("label") is not None else "") for item in sorted_data]
            x = []
            for val in x_raw:
                try:
                    x.append(float(val))
                except (ValueError, TypeError):
                    x.append(str(val))

            y = [float(item.get("y") or item.get("value") or 0) for item in sorted_data]
            color = palette[0]
            ax.plot(x, y, marker='o', color=color, linewidth=2, zorder=4)

            yerr = [float(item.get("yerr") or 0) for item in sorted_data]
            if any(yerr):
                ax.errorbar(x, y, yerr=yerr, fmt='none', ecolor=color, elinewidth=1.5, capsize=3, zorder=3)

    return save_fig_to_bytes(fig, fmt, bg)


def build_barh_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Horizontal Bar Chart")
    # Same request shape as the vertical bar chart: x_label names the CATEGORY column and y_label the VALUE
    # column (that is what the client and the MCP payload builder send). On a horizontal chart the category
    # sits on the vertical axis, so the two titles go on the opposite axes from where a vertical chart puts them.
    category_label = req_data.get("x_label", "Category")
    value_label = req_data.get("y_label", "Value")
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")
    grid_color = style.get("grid_color", "#dddddd")

    fig, ax = plt.subplots(figsize=fig_size((9, 5.5)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, value_label, category_label, style)
    ax.xaxis.grid(True, linestyle="-", color=grid_color, linewidth=0.8)
    ax.yaxis.grid(False)

    is_series = data and isinstance(data[0], dict) and "points" in data[0]

    if is_series:
        palette = resolve_palette(style, len(data))
        all_labels = list(dict.fromkeys(
            pt.get("label", "") for s in data for pt in s.get("points", [])
        ))
        y_pos = np.arange(len(all_labels))
        n_series = len(data)
        total_h = 0.65
        h = total_h / n_series
        offsets = np.linspace(-(total_h - h) / 2, (total_h - h) / 2, n_series)
        for i, series in enumerate(data):
            pts = {pt.get("label"): float(pt.get("value") or 0) for pt in series.get("points", [])}
            vals = [pts.get(lbl, 0) for lbl in all_labels]
            ax.barh(y_pos + offsets[i], vals, height=h, color=palette[i % len(palette)],
                    edgecolor="white", linewidth=0.8, label=series.get("name", f"S{i+1}"))
        ax.set_yticks(y_pos)
        ax.set_yticklabels(all_labels)
        ax.invert_yaxis()   # first row at the top, so a ranked list reads top-down
        apply_legend(ax, style)
    else:
        labels = [str(item.get("label", "")) for item in data]
        values = [float(item.get("value") or 0) for item in data]
        # One series: every bar is a row of the same measurement, so unless a multi-colour palette was chosen
        # explicitly (style.colors with 2+ entries) they share one colour. An item's own "color" still wins.
        single_colour = len(style.get("colors") or []) <= 1
        palette = resolve_palette(style, len(data))
        colors = [item.get("color") or (palette[0] if single_colour else palette[i % len(palette)]) for i, item in enumerate(data)]
        y = range(len(labels))
        ax.barh(y, values, color=colors, edgecolor="white", linewidth=1.2)
        ax.set_yticks(list(y))
        ax.set_yticklabels(labels)
        ax.invert_yaxis()   # first row at the top, so a ranked list reads top-down

    return save_fig_to_bytes(fig, fmt, bg)


def build_pie_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Pie Chart")
    style = req_data.get("style") or {}
    palette = resolve_palette(style, len(data))
    bg = style.get("bg_color", "transparent")
    title_fontsize = style.get("title_fontsize", 14)
    title_fontweight = style.get("title_fontweight", "bold")
    font_family = resolve_font_family(style.get("font_family"))
    font_style = style.get("font_style", "normal")
    text_color = style.get("text_color", "#222222")
    graph_type = req_data.get("graphType")

    labels = [str(item.get("label", "")) for item in data]
    values = [float(item.get("value") or 0) for item in data]
    colors = [item.get("color") or palette[i % len(palette)] for i, item in enumerate(data)]

    fig, ax = plt.subplots(figsize=fig_size((7, 7)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
        ax.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
        ax.set_facecolor(bg)

    wedgeprops = {'edgecolor': 'white', 'linewidth': 1.5}
    pctdistance = 0.6
    if graph_type == "donut":
        wedgeprops['width'] = 0.4
        pctdistance = 0.75

    wedges, texts, autotexts = ax.pie(
        values, labels=labels, autopct='%1.1f%%', startangle=140, colors=colors,
        wedgeprops=wedgeprops, pctdistance=pctdistance
    )

    # Apply custom font styling to labels and percentages
    pie_fontsize = style.get("tick_fontsize", 10)   # the slice labels and percentages are the pie's "ticks"
    for t in texts:
        t.set_family(font_family)
        t.set_style(font_style)
        t.set_color(text_color)
        t.set_fontsize(pie_fontsize)
    for t in autotexts:
        t.set_family(font_family)
        t.set_style(font_style)
        t.set_color(text_color)
        t.set_fontsize(pie_fontsize)

    set_chart_title(ax, title, fontsize=title_fontsize, fontweight=title_fontweight, color=text_color, family=font_family, style=font_style, pad=20)

    apply_legend(ax, style)
    return save_fig_to_bytes(fig, fmt, bg)


def build_scatter_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Scatter Plot")
    x_label = req_data.get("x_label", "X Axis")
    y_label = req_data.get("y_label", "Y Axis")
    style = req_data.get("style") or {}
    palette = resolve_palette(style, _n_series(data))
    bg = style.get("bg_color", "transparent")
    graph_type = req_data.get("graphType")

    fig, ax = plt.subplots(figsize=fig_size((8.5, 5.25)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_label, y_label, style)

    if graph_type == "mean_point":
        all_categories = []
        is_series = data and isinstance(data[0], dict) and "points" in data[0]
        if is_series:
            for series in data:
                for p in series.get("points", []):
                    cat = str(p.get("x") if p.get("x") is not None else p.get("label", ""))
                    if cat not in all_categories and cat.lower() not in ('undefined', 'none', ''):
                        all_categories.append(cat)
        else:
            for item in data:
                cat = str(item.get("x") if item.get("x") is not None else item.get("label", ""))
                if cat not in all_categories and cat.lower() not in ('undefined', 'none', ''):
                    all_categories.append(cat)

        try:
            sorted_categories = sorted(all_categories, key=float)
            all_categories = sorted_categories
        except (ValueError, TypeError):
            all_categories = sorted(all_categories)

        if is_series:
            n_series = len(data)
            for i, series in enumerate(data):
                label = series.get("name", f"Series {i+1}")
                points = series.get("points", [])

                valid_points = []
                x_indices = []
                for p in points:
                    cat = str(p.get("x") if p.get("x") is not None else p.get("label", ""))
                    y_val = p.get("y") if p.get("y") is not None else p.get("value", "")
                    if cat.lower() in ('undefined', 'none', '') or y_val is None or str(y_val).lower() in ('undefined', 'none', ''):
                        continue
                    x_indices.append(all_categories.index(cat))
                    valid_points.append(p)

                y = [float(p.get("y") or p.get("value") or 0) for p in valid_points]
                color = series.get("color") or palette[i % len(palette)]

                offset = 0.0
                if n_series > 1:
                    offsets = np.linspace(-0.15, 0.15, n_series)
                    offset = offsets[i]
                x_plot = [idx + offset for idx in x_indices]

                ax.scatter(x_plot, y, label=label, facecolors='white', edgecolors=color, linewidths=1.5, s=40, zorder=4)

                yerr = [float(p.get("yerr") or 0) for p in valid_points]
                if any(yerr):
                    ax.errorbar(x_plot, y, yerr=yerr, fmt='none', ecolor=color, elinewidth=1.5, capsize=3, zorder=3)
            apply_legend(ax, style)
        else:
            valid_data = []
            for item in data:
                x_val = item.get("x") if item.get("x") is not None else item.get("label", "")
                y_val = item.get("y") if item.get("y") is not None else item.get("value", "")
                if x_val is None or y_val is None or str(x_val).lower() in ('undefined', 'none', '') or str(y_val).lower() in ('undefined', 'none', ''):
                    continue
                valid_data.append(item)

            x_indices = [all_categories.index(str(item.get("x") if item.get("x") is not None else item.get("label", ""))) for item in valid_data]
            y = [float(item.get("y") or item.get("value") or 0) for item in valid_data]
            color = palette[0]

            ax.scatter(x_indices, y, facecolors='white', edgecolors=color, linewidths=1.5, s=40, zorder=4)

            yerr = [float(item.get("yerr") or 0) for item in valid_data]
            if any(yerr):
                ax.errorbar(x_indices, y, yerr=yerr, fmt='none', ecolor=color, elinewidth=1.5, capsize=3, zorder=3)

        if all_categories:
            ax.set_xticks(range(len(all_categories)))
            ax.set_xticklabels(all_categories)
            ax.set_xlim(-0.5, len(all_categories) - 0.5)

    else:
        if data and isinstance(data[0], dict) and "points" in data[0]:
            for i, series in enumerate(data):
                label = series.get("name", f"Series {i+1}")
                points = series.get("points", [])

                valid_points = []
                for p in points:
                    x_val = p.get("x") if p.get("x") is not None else p.get("label")
                    y_val = p.get("y") if p.get("y") is not None else p.get("value")
                    if x_val is None or y_val is None or str(x_val).lower() in ('undefined', 'none', '') or str(y_val).lower() in ('undefined', 'none', ''):
                        continue
                    valid_points.append(p)

                x = [try_float(p.get("x")) for p in valid_points]
                y = [float(p.get("y") or p.get("value") or 0) for p in valid_points]
                color = series.get("color") or palette[i % len(palette)]

                ax.scatter(x, y, label=label, color=color, alpha=0.7, edgecolors='white', linewidths=0.5, zorder=4)

                yerr = [float(p.get("yerr") or 0) for p in valid_points]
                if any(yerr):
                    ax.errorbar(x, y, yerr=yerr, fmt='none', ecolor=color, elinewidth=1.5, capsize=3, zorder=3)
            apply_legend(ax, style)
        else:
            valid_data = []
            for item in data:
                x_val = item.get("x") if item.get("x") is not None else item.get("label")
                y_val = item.get("y") if item.get("y") is not None else item.get("value")
                if x_val is None or y_val is None or str(x_val).lower() in ('undefined', 'none', '') or str(y_val).lower() in ('undefined', 'none', ''):
                    continue
                valid_data.append(item)

            x = [try_float(item.get("x")) for item in valid_data]
            y = [float(item.get("y") or item.get("value") or 0) for item in valid_data]
            color = palette[0]

            ax.scatter(x, y, color=color, alpha=0.7, edgecolors='white', linewidths=0.5, zorder=4)

            yerr = [float(item.get("yerr") or 0) for item in valid_data]
            if any(yerr):
                ax.errorbar(x, y, yerr=yerr, fmt='none', ecolor=color, elinewidth=1.5, capsize=3, zorder=3)

    return save_fig_to_bytes(fig, fmt, bg)


def build_heatmap_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    matrix = req_data.get("matrix", [])
    title = req_data.get("title", "Heatmap")
    x_labels = req_data.get("x_labels", [])
    y_labels = req_data.get("y_labels", [])
    style = req_data.get("style") or {}
    bg = style.get("bg_color", "transparent")
    title_fontsize = style.get("title_fontsize", 14)
    title_fontweight = style.get("title_fontweight", "bold")
    tick_fontsize = style.get("tick_fontsize", 10)
    font_family = resolve_font_family(style.get("font_family"))
    font_style = style.get("font_style", "normal")
    text_color = style.get("text_color", "#222222")

    # Resolve colormap from selected theme palette
    palette = resolve_palette(style)
    if palette and len(palette) > 1:
        cmap = mcolors.LinearSegmentedColormap.from_list("custom_heatmap", palette)
    else:
        cmap = req_data.get("cmap", "viridis")

    fig, ax = plt.subplots(figsize=fig_size((8.5, 6)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
        ax.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
        ax.set_facecolor(bg)
    im = ax.imshow(matrix, cmap=cmap)

    set_chart_title(ax, title, fontsize=title_fontsize, fontweight=title_fontweight, color=text_color, family=font_family, style=font_style, pad=12)

    if x_labels:
        ax.set_xticks(np.arange(len(x_labels)))
        ax.set_xticklabels(x_labels, fontsize=tick_fontsize)
    if y_labels:
        ax.set_yticks(np.arange(len(y_labels)))
        ax.set_yticklabels(y_labels, fontsize=tick_fontsize)

    # Configure font properties for tick labels
    for label in ax.get_xticklabels():
        label.set_family(font_family)
        label.set_style(font_style)
        label.set_color(text_color)
    for label in ax.get_yticklabels():
        label.set_family(font_family)
        label.set_style(font_style)
        label.set_color(text_color)

    cbar = fig.colorbar(im, ax=ax)
    cbar.ax.tick_params(labelcolor=text_color)
    for label in cbar.ax.get_yticklabels():
        label.set_family(font_family)
        label.set_style(font_style)

    plt.tight_layout()

    return save_fig_to_bytes(fig, fmt, bg)


def build_well_plate_heatmap_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Well Plate Heat Map")
    x_label = req_data.get("x_label", "col")
    y_label = req_data.get("y_label", "row")
    style = req_data.get("style") or {}
    bg = style.get("bg_color", "transparent")
    title_fontsize = style.get("title_fontsize", 14)
    title_fontweight = style.get("title_fontweight", "bold")
    axis_fontsize = style.get("axis_fontsize", 12)
    axis_fontweight = style.get("axis_fontweight", "normal")
    tick_fontsize = style.get("tick_fontsize", 10)
    font_family = resolve_font_family(style.get("font_family"))
    font_style = style.get("font_style", "normal")
    text_color = style.get("text_color", "#222222")

    fig, ax = plt.subplots(figsize=fig_size((9, 5.5)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)

    ax.set_facecolor("#EAEAEA")
    ax.set_xlabel(x_label, fontsize=axis_fontsize, fontweight=axis_fontweight, color=text_color, family=font_family, style=font_style, labelpad=8)
    ax.set_ylabel(y_label, fontsize=axis_fontsize, fontweight=axis_fontweight, color=text_color, family=font_family, style=font_style, labelpad=8)
    set_chart_title(ax, title, fontsize=title_fontsize, fontweight=title_fontweight, color=text_color, family=font_family, style=font_style, pad=12)

    for spine in ax.spines.values():
        spine.set_visible(False)

    if not data:
        return save_fig_to_bytes(fig, fmt, bg)

    rows_raw = [item.get("row") for item in data]
    cols_raw = [item.get("col") for item in data]

    values = []
    for item in data:
        try:
            values.append(float(item.get("value") or 0))
        except (ValueError, TypeError):
            values.append(0.0)

    def try_numeric(seq):
        res = []
        is_num = True
        for x in seq:
            try:
                res.append(float(x))
            except (ValueError, TypeError):
                is_num = False
                break
        if is_num:
            return res, True
        return seq, False

    rows_num, rows_is_num = try_numeric(rows_raw)
    cols_num, cols_is_num = try_numeric(cols_raw)

    if cols_is_num:
        x_coords = cols_num
    else:
        unique_cols = sorted(list(set(str(x) for x in cols_raw)))
        x_coords = [unique_cols.index(str(x)) for x in cols_raw]
        ax.set_xticks(range(len(unique_cols)))
        ax.set_xticklabels(unique_cols, fontsize=tick_fontsize)

    invert_y = False
    if rows_is_num:
        y_coords = rows_num
    else:
        unique_rows = sorted(list(set(str(y) for y in rows_raw)))
        y_coords = [unique_rows.index(str(y)) for y in rows_raw]
        ax.set_yticks(range(len(unique_rows)))
        ax.set_yticklabels(unique_rows, fontsize=tick_fontsize)
        invert_y = True

    # Configure font properties for tick labels
    for label in ax.get_xticklabels():
        label.set_family(font_family)
        label.set_style(font_style)
        label.set_color(text_color)
    for label in ax.get_yticklabels():
        label.set_family(font_family)
        label.set_style(font_style)
        label.set_color(text_color)

    colors = style.get("colors") if style else None
    if colors and isinstance(colors, list) and len(colors) > 0:
        cmap = mcolors.LinearSegmentedColormap.from_list("custom_wellplate", colors)
    else:
        cmap = mcolors.LinearSegmentedColormap.from_list("wellplate_cmap", ["#0A2035", "#56B4F9"])

    sc = ax.scatter(x_coords, y_coords, c=values, s=650, edgecolors='black', linewidths=1.2, cmap=cmap, zorder=3)

    if invert_y:
        ax.invert_yaxis()

    ax.grid(True, color="white", linestyle="-", linewidth=1.5, zorder=1)
    ax.set_axisbelow(True)
    ax.margins(x=0.08, y=0.08)

    ax.tick_params(axis="x", direction="out", length=0, labelsize=tick_fontsize, labelcolor=text_color)
    ax.tick_params(axis="y", direction="out", length=0, labelsize=tick_fontsize, labelcolor=text_color)

    cbar = fig.colorbar(sc, ax=ax, pad=0.05, shrink=0.5)
    cbar.outline.set_visible(False)
    cbar.ax.tick_params(size=0, labelsize=tick_fontsize, labelcolor=text_color)
    for label in cbar.ax.get_yticklabels():
        label.set_family(font_family)
        label.set_style(font_style)
    cbar.ax.set_title("value", fontsize=tick_fontsize, pad=10, color=text_color, family=font_family, style=font_style)

    plt.tight_layout()
    return save_fig_to_bytes(fig, fmt, bg)


def build_box_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Box Plot")
    x_label = req_data.get("x_label", "Category")
    y_label = req_data.get("y_label", "Value")
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    fig, ax = plt.subplots(figsize=fig_size((8.5, 5.25)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_label, y_label, style)

    # Check if this is the raw data format
    x_col = req_data.get("x_col")
    y_col = req_data.get("y_col")
    group_col = req_data.get("group_col")

    if x_col and y_col and isinstance(data, list) and len(data) > 0 and "values" not in data[0]:
        df = pd.DataFrame(data)
        if y_col not in df.columns:
            raise ValueError(f"Y Column '{y_col}' not found in dataset columns: {list(df.columns)}")
        if x_col not in df.columns:
            raise ValueError(f"X Column '{x_col}' not found in dataset columns: {list(df.columns)}")
        df[y_col] = pd.to_numeric(df[y_col], errors='coerce')
        df = df.dropna(subset=[y_col])

        try:
            unique_x = sorted(df[x_col].unique(), key=float)
            df[x_col] = pd.Categorical(df[x_col], categories=unique_x, ordered=True)
            df = df.sort_values(x_col)
        except (ValueError, TypeError):
            unique_x = sorted(df[x_col].unique())
            df[x_col] = pd.Categorical(df[x_col], categories=unique_x, ordered=True)
            df = df.sort_values(x_col)

        if group_col and group_col in df.columns:
            hue_order = sorted(df[group_col].unique())
            sns.boxplot(data=df, x=x_col, y=y_col, hue=group_col, hue_order=hue_order,
                        ax=ax, palette=palette)
            # Style each box with darker borders and median line
            for i, patch in enumerate(ax.patches):
                facecolor = patch.get_facecolor()
                darker = darken_color(facecolor, factor=0.6)

                # Find center X of the box patch
                vertices = patch.get_path().vertices
                x_coords = vertices[:, 0]
                y_coords = vertices[:, 1]
                x_coords = x_coords[np.isfinite(x_coords)]
                y_coords = y_coords[np.isfinite(y_coords)]
                if len(x_coords) > 0 and len(y_coords) > 0:
                    x_min, x_max = x_coords.min(), x_coords.max()
                    y_min, y_max = y_coords.min(), y_coords.max()
                    x_center = (x_min + x_max) / 2
                    box_width = x_max - x_min
                    height = y_max - y_min

                    # Find all lines associated with this box's X position
                    box_lines = []
                    for line in ax.lines:
                        line_x = line.get_xdata()
                        if len(line_x) > 0:
                            line_x_center = np.mean(line_x)
                            if abs(line_x_center - x_center) < 1e-3:
                                box_lines.append(line)

                    if len(box_lines) > 0:
                        patch.set_edgecolor(darker)
                        patch.set_linewidth(1.5)

                        if height < 1e-5:
                            # Zero height: draw center circle
                            y_center = (y_min + y_max) / 2
                            ax.plot(x_center, y_center, marker='o', markersize=6,
                                    markerfacecolor=facecolor, markeredgecolor=darker,
                                    markeredgewidth=1.5, zorder=4)
                        else:
                            # Draw circles at top and bottom whisker caps
                            caps = []
                            for line in box_lines:
                                xdata = line.get_xdata()
                                ydata = line.get_ydata()
                                if len(xdata) == 2 and len(ydata) == 2:
                                    is_horizontal = abs(ydata[0] - ydata[1]) < 1e-7
                                    if is_horizontal:
                                        width = abs(xdata[0] - xdata[1])
                                        if width < box_width * 0.9:
                                            caps.append((x_center, ydata[0]))

                            if len(caps) >= 2:
                                x1, y1 = caps[0]
                                x2, y2 = caps[1]
                                ax.plot([x1, x2], [y1, y2], marker='o', markersize=6,
                                        linestyle='None', markerfacecolor=facecolor,
                                        markeredgecolor=darker, markeredgewidth=1.5, zorder=4)

                        # Style all lines associated with this box
                        for line in box_lines:
                            xdata = line.get_xdata()
                            ydata = line.get_ydata()
                            if len(xdata) == 2 and len(ydata) == 2:
                                is_horizontal = abs(ydata[0] - ydata[1]) < 1e-7
                                if is_horizontal:
                                    width = abs(xdata[0] - xdata[1])
                                    if width > box_width * 0.9:
                                        # Median line
                                        line.set_color(darker)
                                        line.set_linewidth(2)
                                    else:
                                        # Cap line
                                        line.set_color(darker)
                                        line.set_linewidth(1.5)
                                else:
                                    # Whisker line (vertical)
                                    line.set_color(darker)
                                    line.set_linewidth(1.5)
            apply_legend(ax, style)
        else:
            sns.boxplot(data=df, x=x_col, y=y_col, ax=ax, palette=palette)
            # Set distinct colors for each box in single series if hue is not used
            for i, patch in enumerate(ax.patches):
                facecolor = palette[i % len(palette)]
                patch.set_facecolor(facecolor)
                darker = darken_color(facecolor, factor=0.6)

                # Find center X of the box patch
                vertices = patch.get_path().vertices
                x_coords = vertices[:, 0]
                y_coords = vertices[:, 1]
                x_coords = x_coords[np.isfinite(x_coords)]
                y_coords = y_coords[np.isfinite(y_coords)]
                if len(x_coords) > 0 and len(y_coords) > 0:
                    x_min, x_max = x_coords.min(), x_coords.max()
                    y_min, y_max = y_coords.min(), y_coords.max()
                    x_center = (x_min + x_max) / 2
                    box_width = x_max - x_min
                    height = y_max - y_min

                    # Find all lines associated with this box's X position
                    box_lines = []
                    for line in ax.lines:
                        line_x = line.get_xdata()
                        if len(line_x) > 0:
                            line_x_center = np.mean(line_x)
                            if abs(line_x_center - x_center) < 1e-3:
                                box_lines.append(line)

                    if len(box_lines) > 0:
                        patch.set_edgecolor(darker)
                        patch.set_linewidth(1.5)

                        if height < 1e-5:
                            # Zero height: draw center circle
                            y_center = (y_min + y_max) / 2
                            ax.plot(x_center, y_center, marker='o', markersize=6,
                                    markerfacecolor=facecolor, markeredgecolor=darker,
                                    markeredgewidth=1.5, zorder=4)
                        else:
                            # Draw circles at top and bottom whisker caps
                            caps = []
                            for line in box_lines:
                                xdata = line.get_xdata()
                                ydata = line.get_ydata()
                                if len(xdata) == 2 and len(ydata) == 2:
                                    is_horizontal = abs(ydata[0] - ydata[1]) < 1e-7
                                    if is_horizontal:
                                        width = abs(xdata[0] - xdata[1])
                                        if width < box_width * 0.9:
                                            caps.append((x_center, ydata[0]))

                            if len(caps) >= 2:
                                x1, y1 = caps[0]
                                x2, y2 = caps[1]
                                ax.plot([x1, x2], [y1, y2], marker='o', markersize=6,
                                        linestyle='None', markerfacecolor=facecolor,
                                        markeredgecolor=darker, markeredgewidth=1.5, zorder=4)

                        # Style all lines associated with this box
                        for line in box_lines:
                            xdata = line.get_xdata()
                            ydata = line.get_ydata()
                            if len(xdata) == 2 and len(ydata) == 2:
                                is_horizontal = abs(ydata[0] - ydata[1]) < 1e-7
                                if is_horizontal:
                                    width = abs(xdata[0] - xdata[1])
                                    if width > box_width * 0.9:
                                        # Median line
                                        line.set_color(darker)
                                        line.set_linewidth(2)
                                    else:
                                        # Cap line
                                        line.set_color(darker)
                                        line.set_linewidth(1.5)
                                else:
                                    # Whisker line (vertical)
                                    line.set_color(darker)
                                    line.set_linewidth(1.5)
    else:
        if isinstance(data, dict):
            labels = list(data.keys())
            values = list(data.values())
        else:
            labels = [item.get("label", f"G{i+1}") for i, item in enumerate(data)]
            values = [item.get("values", []) for item in data]

        bp = ax.boxplot(values, tick_labels=labels, patch_artist=True)

        for i, box in enumerate(bp['boxes']):
            color = palette[i % len(palette)]
            box.set_facecolor(color)
            darker = darken_color(color, factor=0.6)
            box.set_edgecolor(darker)
            box.set_linewidth(1.5)
            # Check if this box has zero height
            vertices = box.get_path().vertices
            x_coords = vertices[:, 0]
            y_coords = vertices[:, 1]
            x_coords = x_coords[np.isfinite(x_coords)]
            y_coords = y_coords[np.isfinite(y_coords)]
            if len(x_coords) > 0 and len(y_coords) > 0:
                x_min, x_max = x_coords.min(), x_coords.max()
                y_min, y_max = y_coords.min(), y_coords.max()
                height = y_max - y_min
                if height < 1e-5:
                    x_center = (x_min + x_max) / 2
                    y_center = (y_min + y_max) / 2
                    ax.plot(x_center, y_center, marker='o', markersize=6,
                            markerfacecolor=color, markeredgecolor=darker,
                            markeredgewidth=1.5, zorder=4)
                else:
                    # Draw circles at top and bottom whisker caps
                    cap1 = bp['caps'][2*i]
                    cap2 = bp['caps'][2*i+1]
                    x1 = np.mean(cap1.get_xdata())
                    y1 = cap1.get_ydata()[0]
                    x2 = np.mean(cap2.get_xdata())
                    y2 = cap2.get_ydata()[0]
                    ax.plot([x1, x2], [y1, y2], marker='o', markersize=6,
                            linestyle='None', markerfacecolor=color,
                            markeredgecolor=darker, markeredgewidth=1.5, zorder=4)

            # Whiskers
            bp['whiskers'][2*i].set_color(darker)
            bp['whiskers'][2*i].set_linewidth(1.5)
            bp['whiskers'][2*i+1].set_color(darker)
            bp['whiskers'][2*i+1].set_linewidth(1.5)

            # Caps
            bp['caps'][2*i].set_color(darker)
            bp['caps'][2*i].set_linewidth(1.5)
            bp['caps'][2*i+1].set_color(darker)
            bp['caps'][2*i+1].set_linewidth(1.5)

            # Median
            bp['medians'][i].set_color(darker)
            bp['medians'][i].set_linewidth(2)

            if i < len(labels):
                box.set_label(labels[i])

        apply_legend(ax, style)
    return save_fig_to_bytes(fig, fmt, bg)


def build_violin_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    title = req_data.get("title", "Violin Plot")
    x_label = req_data.get("x_label", "Category")
    y_label = req_data.get("y_label", "Value")
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    fig, ax = plt.subplots(figsize=fig_size((8.5, 5.25)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_label, y_label, style)

    # Check if this is the raw data format
    x_col = req_data.get("x_col")
    y_col = req_data.get("y_col")
    group_col = req_data.get("group_col")

    if x_col and y_col and isinstance(data, list) and len(data) > 0 and "values" not in data[0]:
        df = pd.DataFrame(data)
        if y_col not in df.columns:
            raise ValueError(f"Y Column '{y_col}' not found in dataset columns: {list(df.columns)}")
        if x_col not in df.columns:
            raise ValueError(f"X Column '{x_col}' not found in dataset columns: {list(df.columns)}")
        df[y_col] = pd.to_numeric(df[y_col], errors='coerce')
        df = df.dropna(subset=[y_col])

        try:
            unique_x = sorted(df[x_col].unique(), key=float)
            df[x_col] = pd.Categorical(df[x_col], categories=unique_x, ordered=True)
            df = df.sort_values(x_col)
        except (ValueError, TypeError):
            unique_x = sorted(df[x_col].unique())
            df[x_col] = pd.Categorical(df[x_col], categories=unique_x, ordered=True)
            df = df.sort_values(x_col)

        if group_col and group_col in df.columns:
            hue_order = sorted(df[group_col].unique())
            sns.violinplot(data=df, x=x_col, y=y_col, hue=group_col, hue_order=hue_order,
                           ax=ax, palette=palette, inner="quartile")
            apply_legend(ax, style)
        else:
            sns.violinplot(data=df, x=x_col, y=y_col, ax=ax, palette=palette, inner="quartile")
    else:
        if isinstance(data, dict):
            labels = list(data.keys())
            values = list(data.values())
        else:
            labels = [item.get("label", f"G{i+1}") for i, item in enumerate(data)]
            values = [item.get("values", []) for item in data]

        parts = ax.violinplot(values, showmeans=False, showmedians=True, showextrema=True)

        for i, pc in enumerate(parts['bodies']):
            color = palette[i % len(palette)]
            pc.set_facecolor(color)
            pc.set_edgecolor('black')
            pc.set_alpha(0.7)
            if i < len(labels):
                pc.set_label(labels[i])

        for partname in ('cbars', 'cmins', 'cmaxes', 'cmedians'):
            vp = parts[partname]
            vp.set_edgecolor('black')
            vp.set_linewidth(1)

        ax.set_xticks(np.arange(1, len(labels) + 1))
        ax.set_xticklabels(labels)

        apply_legend(ax, style)
    return save_fig_to_bytes(fig, fmt, bg)


def build_mixed_traces_bytes(req_data: dict, fmt: str = "png") -> bytes:
    traces = req_data.get("traces", [])
    layout = req_data.get("layout", {})
    style = req_data.get("style") or {}
    palette = resolve_palette(style, len(traces))
    bg = style.get("bg_color", "transparent")

    title = layout.get("title", "Plot")
    if isinstance(title, dict):
        title = title.get("text", "Plot")

    xaxis = layout.get("xaxis", {})
    x_label = xaxis.get("title", "X Axis")
    if isinstance(x_label, dict):
        x_label = x_label.get("text", "X Axis")

    yaxis = layout.get("yaxis", {})
    y_label = yaxis.get("title", "Y Axis")
    if isinstance(y_label, dict):
        y_label = y_label.get("text", "Y Axis")

    fig, ax = plt.subplots(figsize=fig_size((8.5, 5.25)), dpi=150)
    if bg == "transparent":
        fig.patch.set_facecolor("none")
    else:
        fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_label, y_label, style)

    for i, trace in enumerate(traces):
        mode = trace.get("mode", "lines")
        x = trace.get("x", [])
        y = trace.get("y", [])
        name = trace.get("name", "")

        marker = trace.get("marker", {})
        line = trace.get("line", {})
        color = marker.get("color") or line.get("color") or palette[i % len(palette)]

        if "markers" in mode:
            ax.scatter(x, y, label=name if "lines" not in mode else None, color=color, alpha=0.7, edgecolors='white', linewidths=0.5)
        if "lines" in mode:
            ax.plot(x, y, label=name, color=color, linewidth=line.get("width", 1.5))

    if any(t.get("showlegend", True) for t in traces):
        ax.legend(bbox_to_anchor=(1.02, 1), loc='upper left', borderaxespad=0.)

    return save_fig_to_bytes(fig, fmt, bg)


def build_histogram_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    title = req_data.get("title", "Histogram")
    x_label = req_data.get("x_label", "Values")
    y_label = req_data.get("y_label", "Frequency")

    # Allow specifying a column
    col = req_data.get("column")
    if col and isinstance(data[0], dict):
        vals = [float(item.get(col, 0)) for item in data if item.get(col) is not None]
    else:
        # Assuming data is a simple list of numbers
        vals = [float(x) for x in data if x is not None]

    bins = req_data.get("bins", 20)

    fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
    apply_prism_style(ax, title, x_label, y_label, style)

    ax.hist(vals, bins=bins, color=palette[0], edgecolor='white', alpha=0.8)
    return save_fig_to_bytes(fig, fmt, bg)


def build_bubble_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    title = req_data.get("title", "Bubble Chart")
    x_label = req_data.get("x_label", "X")
    y_label = req_data.get("y_label", "Y")

    fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
    apply_prism_style(ax, title, x_label, y_label, style)

    x = [float(p.get("x", 0)) for p in data if p is not None]
    y = [float(p.get("y", 0)) for p in data if p is not None]
    z = [float(p.get("z", 10)) for p in data if p is not None]

    # Scale Z so it represents area nicely
    sizes = [val * 10 for val in z]

    ax.scatter(x, y, s=sizes, color=palette[0], alpha=0.6, edgecolors="white", linewidth=0.5)
    return save_fig_to_bytes(fig, fmt, bg)


def build_radar_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Radar Chart")

    # Ensure labels and values match
    labels = req_data.get("labels", [k for k in data[0].keys() if k != 'name'] if data else [])

    fig = plt.figure(figsize=fig_size((6, 6)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)

    ax = fig.add_subplot(111, polar=True)
    if bg != "transparent": ax.set_facecolor(bg)

    angles = np.linspace(0, 2 * np.pi, len(labels), endpoint=False).tolist()
    angles += angles[:1]

    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_thetagrids(np.degrees(angles[:-1]), labels, fontsize=style.get("axis_fontsize", 10))
    set_chart_title(ax, title, weight="bold", size=style.get("title_fontsize", 14), pad=20)

    for i, item in enumerate(data):
        name = item.get("name", f"Group {i+1}")
        values = [float(item.get(l, 0)) for l in labels]
        values += values[:1]

        color = palette[i % len(palette)]
        ax.plot(angles, values, color=color, linewidth=2, label=name)
        ax.fill(angles, values, color=color, alpha=0.25)

    ax.legend(loc='upper right', bbox_to_anchor=(1.3, 1.1))
    return save_fig_to_bytes(fig, fmt, bg)


def build_volcano_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    title = req_data.get("title", "Volcano Plot")
    x_label = req_data.get("x_label", "Log2 Fold Change")
    y_label = req_data.get("y_label", "-Log10(P-value)")

    fc_col = req_data.get("fc_col", "logFC")
    p_col = req_data.get("p_col", "pvalue")

    # Thresholds
    p_thresh = req_data.get("p_thresh", 0.05)
    fc_thresh = req_data.get("fc_thresh", 1.0)

    log_p_thresh = -np.log10(p_thresh)

    x = []
    y = []
    colors = []

    for item in data:
        fc = float(item.get(fc_col, 0))
        p = float(item.get(p_col, 1))

        # Avoid log(0)
        p = max(p, 1e-300)
        logp = -np.log10(p)

        x.append(fc)
        y.append(logp)

        # Color logic: Significant Up (red), Down (blue), Not sig (grey)
        if logp >= log_p_thresh and fc >= fc_thresh:
            colors.append(palette[1] if len(palette) > 1 else "red")  # Up
        elif logp >= log_p_thresh and fc <= -fc_thresh:
            colors.append(palette[0] if len(palette) > 0 else "blue")  # Down
        else:
            colors.append("#dddddd")  # Not sig

    fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
    apply_prism_style(ax, title, x_label, y_label, style)

    ax.scatter(x, y, c=colors, alpha=0.7, edgecolors="none", s=15)

    # Draw threshold lines
    ax.axhline(y=log_p_thresh, color="gray", linestyle="--", linewidth=1)
    ax.axvline(x=fc_thresh, color="gray", linestyle="--", linewidth=1)
    ax.axvline(x=-fc_thresh, color="gray", linestyle="--", linewidth=1)

    return save_fig_to_bytes(fig, fmt, bg)


def build_swarm_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    title = req_data.get("title", "Swarm Plot")
    x_label = req_data.get("x_label", "Groups")
    y_label = req_data.get("y_label", "Values")

    x_col = req_data.get("x_col", "group")
    y_col = req_data.get("y_col", "value")

    df = pd.DataFrame(data)

    fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
    apply_prism_style(ax, title, x_label, y_label, style)

    sns.swarmplot(data=df, x=x_col, y=y_col, palette=palette, ax=ax, size=4)
    return save_fig_to_bytes(fig, fmt, bg)


def build_survival_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    title = req_data.get("title", "Kaplan-Meier Survival")
    x_label = req_data.get("x_label", "Time")
    y_label = req_data.get("y_label", "Survival Probability")

    time_col = req_data.get("time_col", "time")
    event_col = req_data.get("event_col", "event")
    group_col = req_data.get("group_col", "group")

    df = pd.DataFrame(data)

    fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
    apply_prism_style(ax, title, x_label, y_label, style)

    kmf = KaplanMeierFitter()

    if group_col in df.columns:
        groups = df[group_col].unique()
        for i, group in enumerate(groups):
            mask = df[group_col] == group
            kmf.fit(df[time_col][mask], df[event_col][mask], label=str(group))
            kmf.plot_survival_function(ax=ax, color=palette[i % len(palette)], ci_show=True)
    else:
        kmf.fit(df[time_col], df[event_col], label="All")
        kmf.plot_survival_function(ax=ax, color=palette[0], ci_show=True)

    ax.set_ylim(0, 1.05)
    return save_fig_to_bytes(fig, fmt, bg)


def build_ternary_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")

    title = req_data.get("title", "Ternary Plot")

    t_col = req_data.get("top_col", "top")
    l_col = req_data.get("left_col", "left")
    r_col = req_data.get("right_col", "right")

    t = [float(item.get(t_col, 0)) for item in data]
    l = [float(item.get(l_col, 0)) for item in data]
    r = [float(item.get(r_col, 0)) for item in data]

    fig = plt.figure(figsize=fig_size((6, 6)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)

    ax = fig.add_subplot(111, projection='ternary')
    if bg != "transparent": ax.set_facecolor(bg)

    ax.scatter(t, l, r, color=palette[0], alpha=0.7, edgecolors="white", zorder=3)

    ax.set_tlabel(t_col)
    ax.set_llabel(l_col)
    ax.set_rlabel(r_col)

    set_chart_title(ax, title, pad=20, weight="bold", size=style.get("title_fontsize", 14))

    return save_fig_to_bytes(fig, fmt, bg)


# ── Advanced Biological Graph Builders ─────────────────────────────


def build_doseresponse_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Dose-Response Curve")

    x_col = req_data.get("x_col") or "concentration"
    y_col = req_data.get("y_col") or "response"
    group_col = req_data.get("group_col")

    fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_col, y_col, style)

    from scipy.optimize import curve_fit

    def log_logistic4(lx, bottom, top, log_ec50, hill):
        return bottom + (top - bottom) / (1.0 + 10.0**((lx - log_ec50) * hill))

    def prepare_x_fitted(df_group):
        x_vals = df_group[x_col].values
        non_zero_x = x_vals[x_vals > 0]
        if len(non_zero_x) > 0:
            min_nz = np.min(non_zero_x)
            return np.where(x_vals == 0, min_nz * 0.1, x_vals), min_nz, np.max(non_zero_x)
        return np.where(x_vals == 0, 1e-3, x_vals), 1.0, 1.0

    df = pd.DataFrame(data)
    if x_col not in df.columns or y_col not in df.columns or len(df) == 0:
        return save_fig_to_bytes(fig, fmt, bg)

    df[x_col] = pd.to_numeric(df[x_col], errors='coerce')
    df[y_col] = pd.to_numeric(df[y_col], errors='coerce')
    df = df.dropna(subset=[x_col, y_col])

    if len(df) == 0:
        return save_fig_to_bytes(fig, fmt, bg)

    global_min_nonzero = None
    global_max_nonzero = None

    has_groups = group_col and group_col in df.columns and df[group_col].nunique() > 1

    if has_groups:
        groups = df[group_col].unique()
        for i, group_name in enumerate(groups):
            df_g = df[df[group_col] == group_name]
            if len(df_g) < 2:
                continue
            x_fit, min_nz, max_nz = prepare_x_fitted(df_g)
            if global_min_nonzero is None or min_nz < global_min_nonzero:
                global_min_nonzero = min_nz
            if global_max_nonzero is None or max_nz > global_max_nonzero:
                global_max_nonzero = max_nz

            y_vals = df_g[y_col].values
            log_x = np.log10(x_fit)
            y_min, y_max = np.min(y_vals), np.max(y_vals)
            y_span = max(y_max - y_min, 1e-5)

            bottom_min = 0.0 if y_min >= 0 else y_min - 2.0 * y_span
            bounds = (
                [bottom_min, y_min - 2.0 * y_span, np.min(log_x) - 2.0, -10.0],
                [y_max, y_max + 2.0 * y_span, np.max(log_x) + 2.0, 10.0]
            )
            p0 = [y_min, y_max, np.median(log_x), 1.0]

            popt = None
            # A 4-parameter logistic needs at least 4 points; fewer gives a meaningless fit
            if len(df_g) >= 4:
                try:
                    popt, _ = curve_fit(log_logistic4, log_x, y_vals, p0=p0, bounds=bounds, maxfev=10000)
                except Exception:
                    try:
                        popt, _ = curve_fit(log_logistic4, log_x, y_vals, p0=p0, maxfev=5000)
                    except Exception:
                        popt = None

            color = palette[i % len(palette)]
            label_suffix = ""
            if popt is not None:
                bottom, top, log_ec50, hill = popt
                ec50 = 10.0**log_ec50
                label_suffix = f" ($EC_{{50}}$: {ec50:.4g})"

            ax.scatter(x_fit, y_vals, color=color, label=f"{group_name} Data", alpha=0.75, edgecolors='white', linewidths=0.5, zorder=4)
            if popt is not None:
                log_x_smooth = np.linspace(np.min(log_x), np.max(log_x), 500)
                y_smooth = log_logistic4(log_x_smooth, *popt)
                x_smooth = 10.0**log_x_smooth
                ax.plot(x_smooth, y_smooth, color=color, label=f"{group_name} Fit{label_suffix}", linewidth=2, zorder=3)
    else:
        x_fit, min_nz, max_nz = prepare_x_fitted(df)
        global_min_nonzero = min_nz
        global_max_nonzero = max_nz
        y_vals = df[y_col].values
        log_x = np.log10(x_fit)
        y_min, y_max = np.min(y_vals), np.max(y_vals)
        y_span = max(y_max - y_min, 1e-5)

        bottom_min = 0.0 if y_min >= 0 else y_min - 2.0 * y_span
        bounds = (
            [bottom_min, y_min - 2.0 * y_span, np.min(log_x) - 2.0, -10.0],
            [y_max, y_max + 2.0 * y_span, np.max(log_x) + 2.0, 10.0]
        )
        p0 = [y_min, y_max, np.median(log_x), 1.0]

        popt = None
        if len(df) >= 4:  # 4PL has 4 parameters; fewer points can't be fitted meaningfully
            try:
                popt, _ = curve_fit(log_logistic4, log_x, y_vals, p0=p0, bounds=bounds, maxfev=10000)
            except Exception:
                try:
                    popt, _ = curve_fit(log_logistic4, log_x, y_vals, p0=p0, maxfev=5000)
                except Exception:
                    popt = None

        color = palette[0]
        label = "Data Points"
        ax.scatter(x_fit, y_vals, color=color, label=label, alpha=0.75, edgecolors='white', linewidths=0.5, zorder=4)

        if popt is not None:
            bottom, top, log_ec50, hill = popt
            ec50 = 10.0**log_ec50
            smooth_label = "4PL Fit"
            if ec50 is not None:
                smooth_label += f" ($EC_{{50}}$: {ec50:.4g})"
            log_x_smooth = np.linspace(np.min(log_x), np.max(log_x), 500)
            y_smooth = log_logistic4(log_x_smooth, *popt)
            x_smooth = 10.0**log_x_smooth
            ax.plot(x_smooth, y_smooth, color=palette[1] if len(palette) > 1 else color, label=smooth_label, linewidth=2, zorder=3)

    ax.set_xscale("log")

    if global_min_nonzero is not None:
        start_dec = int(np.floor(np.log10(global_min_nonzero * 0.1)))
        end_dec = int(np.ceil(np.log10(global_max_nonzero)))
        ticks = [10.0**i for i in range(start_dec, end_dec + 1)]
        labels = []
        for i in range(start_dec, end_dec + 1):
            if i == start_dec:
                labels.append("0")
            else:
                labels.append(f"$10^{{{i}}}$")
        ax.set_xticks(ticks)
        ax.set_xticklabels(labels)

    apply_legend(ax, style)
    return save_fig_to_bytes(fig, fmt, bg)


def build_enzymekinetics_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Enzyme Kinetics")

    x_col = req_data.get("x_col") or "substrate"
    y_col = req_data.get("y_col") or "velocity"
    show_lb = req_data.get("show_lineweaver_burk", False)

    x_vals = []
    y_vals = []
    for item in data:
        try:
            x_vals.append(float(item[x_col]))
            y_vals.append(float(item[y_col]))
        except (KeyError, ValueError, TypeError):
            continue

    if not x_vals or not y_vals:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    x_vals = np.array(x_vals)
    y_vals = np.array(y_vals)

    from scipy.optimize import curve_fit

    def michaelis_menten(s, vmax, km):
        return (vmax * s) / (km + s)

    p0 = [max(y_vals), np.median(x_vals)]
    vmax, km = None, None
    try:
        popt, pcov = curve_fit(michaelis_menten, x_vals, y_vals, p0=p0, maxfev=5000)
        vmax, km = popt
    except Exception:
        popt = None

    if show_lb:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=fig_size((12, 5)), dpi=150)
        if bg == "transparent": fig.patch.set_facecolor("none")
        else: fig.patch.set_facecolor(bg)
        apply_prism_style(ax1, title, x_col, y_col, style)
        apply_prism_style(ax2, "Lineweaver-Burk Plot", f"1/{x_col}", f"1/{y_col}", style)

        ax1.scatter(x_vals, y_vals, color=palette[0], label="Data Points", alpha=0.75, edgecolors='white', linewidths=0.5, zorder=4)
        if popt is not None:
            s_smooth = np.linspace(0, max(x_vals) * 1.1, 500)
            v_smooth = michaelis_menten(s_smooth, *popt)
            ax1.plot(s_smooth, v_smooth, color=palette[1], label=f"MM Fit ($V_{{max}}$: {vmax:.3g}, $K_m$: {km:.3g})", linewidth=2, zorder=3)
        ax1.set_xlim(left=0)
        ax1.set_ylim(bottom=0)
        ax1.legend(loc="best")

        inv_x = 1.0 / x_vals
        inv_y = 1.0 / y_vals
        ax2.scatter(inv_x, inv_y, color=palette[2], label="Reciprocal Points", alpha=0.75, edgecolors='white', linewidths=0.5, zorder=4)
        if popt is not None:
            slope = km / vmax
            intercept = 1.0 / vmax
            inv_x_smooth = np.linspace(0, max(inv_x) * 1.1, 500)
            inv_y_smooth = slope * inv_x_smooth + intercept
            ax2.plot(inv_x_smooth, inv_y_smooth, color=palette[3], label="Linear Reciprocal Fit", linewidth=2, zorder=3)
        ax2.legend(loc="best")
    else:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        if bg == "transparent": fig.patch.set_facecolor("none")
        else: fig.patch.set_facecolor(bg)
        apply_prism_style(ax, title, x_col, y_col, style)

        ax.scatter(x_vals, y_vals, color=palette[0], label="Data Points", alpha=0.75, edgecolors='white', linewidths=0.5, zorder=4)
        if popt is not None:
            s_smooth = np.linspace(0, max(x_vals) * 1.1, 500)
            v_smooth = michaelis_menten(s_smooth, *popt)
            ax.plot(s_smooth, v_smooth, color=palette[1], label=f"MM Fit ($V_{{max}}$: {vmax:.3g}, $K_m$: {km:.3g})", linewidth=2, zorder=3)
        ax.set_xlim(left=0)
        ax.set_ylim(bottom=0)
        ax.legend(loc="best")

    return save_fig_to_bytes(fig, fmt, bg)


def build_clusteredheatmap_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Clustered Heatmap")

    columns = req_data.get("columns", [])
    metric = req_data.get("metric", "euclidean")

    if not data or not columns:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    df = pd.DataFrame(data)[columns].apply(pd.to_numeric, errors='coerce').dropna()
    if df.empty:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    cmap = sns.diverging_palette(220, 20, as_cmap=True) if style.get("diverging", True) else sns.cubehelix_palette(as_cmap=True)

    g = sns.clustermap(df, cmap=cmap, metric=metric, figsize=fig_size((7, 7)))
    if title_visible():
        g.fig.suptitle(title, y=1.02, weight="bold", size=style.get("title_fontsize", 14))

    if bg == "transparent":
        g.fig.patch.set_facecolor("none")
        g.ax_heatmap.set_facecolor("none")
    else:
        g.fig.patch.set_facecolor(bg)

    import io
    buf = io.BytesIO()
    g.savefig(buf, format=fmt, bbox_inches="tight", transparent=(bg == "transparent"), dpi=current_render_dpi())
    plt.close(g.fig)
    return buf.getvalue()


def build_pcabiplot_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "PCA Biplot")

    columns = req_data.get("columns", [])
    group_col = req_data.get("group_col")

    if not data or len(columns) < 2:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    df_full = pd.DataFrame(data)
    df_features = df_full[columns].apply(pd.to_numeric, errors='coerce').dropna()
    if df_features.empty:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    from sklearn.decomposition import PCA
    from sklearn.preprocessing import StandardScaler

    scaler = StandardScaler()
    scaled_data = scaler.fit_transform(df_features)

    pca = PCA(n_components=2)
    pca_features = pca.fit_transform(scaled_data)

    fig, ax = plt.subplots(figsize=fig_size((7.5, 5.5)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)

    var_explained = pca.explained_variance_ratio_ * 100
    apply_prism_style(
        ax, title,
        f"PC1 ({var_explained[0]:.2f}% Var)",
        f"PC2 ({var_explained[1]:.2f}% Var)",
        style
    )

    if group_col and group_col in df_full.columns:
        groups = df_full.loc[df_features.index, group_col].values
        unique_groups = list(np.unique(groups))
        for i, u_group in enumerate(unique_groups):
            mask = (groups == u_group)
            ax.scatter(
                pca_features[mask, 0], pca_features[mask, 1],
                color=palette[i % len(palette)], label=str(u_group),
                alpha=0.75, edgecolors='white', linewidths=0.5, zorder=3
            )
        ax.legend(loc="best")
    else:
        ax.scatter(
            pca_features[:, 0], pca_features[:, 1],
            color=palette[0], alpha=0.75, edgecolors='white', linewidths=0.5, zorder=3
        )

    loadings = pca.components_.T * np.sqrt(pca.explained_variance_)
    scale_factor = min(
        (max(pca_features[:, 0]) - min(pca_features[:, 0])) / max(np.abs(loadings[:, 0])) * 0.4,
        (max(pca_features[:, 1]) - min(pca_features[:, 1])) / max(np.abs(loadings[:, 1])) * 0.4
    )
    for i, feature in enumerate(columns):
        ax.arrow(
            0, 0, loadings[i, 0] * scale_factor, loadings[i, 1] * scale_factor,
            color=palette[(i + 4) % len(palette)], alpha=0.9, width=0.03, head_width=0.1, zorder=4
        )
        ax.text(
            loadings[i, 0] * scale_factor * 1.15, loadings[i, 1] * scale_factor * 1.15,
            feature, color="#222222", ha="center", va="center", weight="bold", fontsize=8, zorder=5
        )

    return save_fig_to_bytes(fig, fmt, bg)


def build_circos_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Circos Plot")

    source_col = req_data.get("source_col") or "source"
    target_col = req_data.get("target_col") or "target"
    weight_col = req_data.get("weight_col")

    if not data:
        fig, ax = plt.subplots(figsize=fig_size((6, 6)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    df = pd.DataFrame(data)
    all_nodes = list(pd.concat([df[source_col], df[target_col]]).dropna().unique())
    num_nodes = len(all_nodes)

    fig = plt.figure(figsize=fig_size((6, 6)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)

    ax = fig.add_subplot(111, projection='polar')
    if bg != "transparent": ax.set_facecolor(bg)
    else: ax.set_facecolor("none")

    ax.grid(False)
    ax.spines['polar'].set_visible(False)
    ax.set_xticklabels([])
    ax.set_yticklabels([])

    if num_nodes == 0:
        return save_fig_to_bytes(fig, fmt, bg)

    node_angles = {}
    segment_size = 2 * math.pi / num_nodes
    pad = 0.05
    for i, node in enumerate(all_nodes):
        start_angle = i * segment_size + pad
        end_angle = (i + 1) * segment_size - pad
        node_angles[node] = (start_angle, end_angle, (start_angle + end_angle) / 2.0)

        theta = np.linspace(start_angle, end_angle, 100)
        ax.plot(theta, np.ones(100) * 1.0, color=palette[i % len(palette)], linewidth=8)

        label_angle = node_angles[node][2]
        rotation = np.rad2deg(label_angle)
        if label_angle > math.pi / 2.0 and label_angle < 3.0 * math.pi / 2.0:
            rotation += 180.0
        ax.text(
            label_angle, 1.15, str(node), ha="center", va="center",
            rotation=rotation, rotation_mode="anchor", weight="bold", fontsize=9
        )

    for index, row in df.iterrows():
        s = row.get(source_col)
        t = row.get(target_col)
        if pd.isna(s) or pd.isna(t) or s not in node_angles or t not in node_angles:
            continue

        w = float(row.get(weight_col, 1)) if weight_col else 1
        s_angle = node_angles[s][2]
        t_angle = node_angles[t][2]

        r_points = [1.0, 0.0, 1.0]
        theta_points = [s_angle, (s_angle + t_angle)/2.0 + math.pi, t_angle]

        t_space = np.linspace(0, 1, 100)
        r_bezier = (1-t_space)**2 * r_points[0] + 2*(1-t_space)*t_space * r_points[1] + t_space**2 * r_points[2]
        theta_bezier = (1-t_space)**2 * theta_points[0] + 2*(1-t_space)*t_space * theta_points[1] + t_space**2 * theta_points[2]

        color = palette[all_nodes.index(s) % len(palette)]
        ax.plot(theta_bezier, r_bezier, color=color, alpha=0.35, linewidth=w * 1.5)

    set_chart_title(ax, title, pad=30, weight="bold", size=style.get("title_fontsize", 14))
    return save_fig_to_bytes(fig, fmt, bg)


def build_sequencelogo_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Sequence Logo")

    seq_col = req_data.get("sequence_col") or "sequence"
    sequences = [str(item.get(seq_col)).upper() for item in data if item.get(seq_col)]

    if not sequences:
        fig, ax = plt.subplots(figsize=fig_size((7, 3.5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    seq_len = min(len(s) for s in sequences)
    if seq_len == 0:
        fig, ax = plt.subplots(figsize=fig_size((7, 3.5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    from collections import Counter
    counts_list = []
    for col_idx in range(seq_len):
        col_chars = [s[col_idx] for s in sequences]
        counts_list.append(Counter(col_chars))

    color_map = {
        "A": "#31A354", "T": "#E31A1C", "U": "#E31A1C",
        "G": "#E0A300", "C": "#1F78B4",
        "N": "#808080", "R": "#E31A1C", "K": "#E31A1C",
        "D": "#1F78B4", "E": "#1F78B4", "H": "#1F78B4"
    }

    fig, ax = plt.subplots(figsize=fig_size((8, 4)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)
    ax.set_facecolor("none")

    apply_prism_style(ax, title, "Sequence Position", "Information Content (Bits)", style)

    total_seqs = len(sequences)
    for col_idx, counts in enumerate(counts_list):
        entropy = 0.0
        for char, count in counts.items():
            freq = count / total_seqs
            entropy -= freq * math.log2(freq)

        info_content = max(0.0, 2.0 - entropy)

        stacked_chars = sorted(counts.items(), key=lambda pair: pair[1])
        current_height = 0.0
        for char, count in stacked_chars:
            freq = count / total_seqs
            char_height = freq * info_content
            if char_height < 0.01:
                continue

            color = color_map.get(char, "#A1A9B0")
            ax.bar(
                col_idx + 1, char_height, bottom=current_height,
                width=0.75, color=color, alpha=0.3, edgecolor=color, linewidth=1.5
            )
            ax.text(
                col_idx + 1, current_height + (char_height / 2.0), char,
                color=color, ha="center", va="center", weight="bold", fontsize=11
            )
            current_height += char_height

    ax.set_xlim(0.5, seq_len + 0.5)
    ax.set_ylim(0.0, 2.1)
    ax.set_xticks(range(1, seq_len + 1))
    return save_fig_to_bytes(fig, fmt, bg)


def build_violinjitter_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    palette = resolve_palette(style)
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Jittered Violin Plot")

    x_col = req_data.get("x_col") or "category"
    y_col = req_data.get("y_col") or "value"
    show_jitter = req_data.get("show_jitter", True)

    if not data:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    df = pd.DataFrame(data)
    df[y_col] = pd.to_numeric(df[y_col], errors='coerce')
    df = df.dropna(subset=[y_col])

    fig, ax = plt.subplots(figsize=fig_size((7.5, 5.25)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)
    apply_prism_style(ax, title, x_col, y_col, style)

    sns.violinplot(
        data=df, x=x_col, y=y_col, palette=palette, ax=ax,
        inner=None, color=".8", linewidth=1.5, zorder=2
    )
    for art in ax.collections:
        art.set_alpha(0.4)

    if show_jitter:
        sns.stripplot(
            data=df, x=x_col, y=y_col, color="#222222",
            jitter=0.15, size=4, alpha=0.75, ax=ax, zorder=3
        )

    return save_fig_to_bytes(fig, fmt, bg)


def build_dendrogram_chart_bytes(req_data: dict, fmt: str = "png") -> bytes:
    data = req_data.get("data", [])
    style = req_data.get("style") or {}
    bg = style.get("bg_color", "transparent")
    title = req_data.get("title", "Dendrogram Tree")

    columns = req_data.get("columns", [])
    label_col = req_data.get("label_col")

    if not data or not columns:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    df_full = pd.DataFrame(data)
    df_features = df_full[columns].apply(pd.to_numeric, errors='coerce').dropna()
    if df_features.empty:
        fig, ax = plt.subplots(figsize=fig_size((7, 5)), dpi=150)
        return save_fig_to_bytes(fig, fmt, bg)

    from scipy.cluster.hierarchy import linkage, dendrogram

    Z = linkage(df_features, method=style.get("linkage_method", "ward"), metric=style.get("linkage_metric", "euclidean"))

    fig, ax = plt.subplots(figsize=fig_size((8.5, 4.5)), dpi=150)
    if bg == "transparent": fig.patch.set_facecolor("none")
    else: fig.patch.set_facecolor(bg)
    ax.set_facecolor("none")

    apply_prism_style(ax, title, "", "Distance", style)

    labels = None
    if label_col and label_col in df_full.columns:
        labels = df_full.loc[df_features.index, label_col].astype(str).tolist()

    dendrogram(
        Z, ax=ax, labels=labels,
        leaf_rotation=45, leaf_font_size=9,
        color_threshold=style.get("color_threshold")
    )

    ax.spines['bottom'].set_visible(False)
    ax.xaxis.grid(False)
    ax.tick_params(axis="x", direction="out", length=0)
    return save_fig_to_bytes(fig, fmt, bg)
