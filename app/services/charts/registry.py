"""Strategy + Registry: maps a chart-type URL slug to its builder function.

Adding a new chart type later means adding one entry here, not touching the router. The
mapping is by function NAME (resolved via getattr on first use, not by direct reference) so
this file's shape doesn't depend on exactly how builders.py orders its definitions — it fails
loudly (AttributeError) on first use if a mapped function is ever missing/renamed, which is
preferable to a silent 404 at request time.

Every chart type is exposed only via `/chart/{type}/base64` (see app/routers/charts.py) —
the plain, non-base64 route was removed as confirmed-dead code (no caller: not the client,
not Spring's ChartController).
"""
from __future__ import annotations

import importlib
from collections.abc import Iterator, Mapping
from typing import Callable

_SLUG_TO_FUNCTION_NAME: dict[str, str] = {
    "bar": "build_bar_chart_bytes",
    "line": "build_line_chart_bytes",
    "barh": "build_barh_chart_bytes",
    "pie": "build_pie_chart_bytes",
    "scatter": "build_scatter_chart_bytes",
    "heatmap": "build_heatmap_chart_bytes",
    "well_plate": "build_well_plate_heatmap_chart_bytes",
    "box": "build_box_chart_bytes",
    "violin": "build_violin_chart_bytes",
    "mixed-traces": "build_mixed_traces_bytes",
    "histogram": "build_histogram_chart_bytes",
    "bubble": "build_bubble_chart_bytes",
    "radar": "build_radar_chart_bytes",
    "volcano": "build_volcano_chart_bytes",
    "swarm": "build_swarm_chart_bytes",
    "survival": "build_survival_chart_bytes",
    "ternary": "build_ternary_chart_bytes",
    "doseresponse": "build_doseresponse_chart_bytes",
    "enzymekinetics": "build_enzymekinetics_chart_bytes",
    "clusteredheatmap": "build_clusteredheatmap_chart_bytes",
    "pcabiplot": "build_pcabiplot_chart_bytes",
    "circos": "build_circos_chart_bytes",
    "sequencelogo": "build_sequencelogo_chart_bytes",
    "violinjitter": "build_violinjitter_chart_bytes",
    "dendrogram": "build_dendrogram_chart_bytes",
}

class _LazyBuilders(Mapping):
    """slug -> builder, where the chart stack (pandas, matplotlib, scipy, sklearn, seaborn, lifelines: ~165 MB) is only imported
    when a builder is first looked up. Listing the slugs or testing `slug in CHART_BUILDERS` stays free, so a service that is
    mostly rendering slides in a browser does not carry the chart libraries in memory until the first chart request.
    A missing/renamed function still fails loudly, on that first lookup instead of at startup (the registry test covers every slug)."""

    def __init__(self, names: dict[str, str]) -> None:
        self._names = names
        self._module = None

    def _builders(self):
        if self._module is None:
            self._module = importlib.import_module("app.services.charts.builders")
        return self._module

    def __getitem__(self, slug: str) -> Callable[[dict, str], bytes]:
        fn_name = self._names[slug]  # KeyError for an unknown slug, without importing anything
        return getattr(self._builders(), fn_name)

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


CHART_BUILDERS: Mapping[str, Callable[[dict, str], bytes]] = _LazyBuilders(_SLUG_TO_FUNCTION_NAME)
