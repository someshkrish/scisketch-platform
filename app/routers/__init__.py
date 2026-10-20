"""Which routers a deployment serves.

One image can run as the whole platform or as a slice of it (for example only slide/poster exports on a small host).
`ENABLED_ROUTERS` (see `Settings`) lists the router modules to mount; "all" mounts every one. `health` is always mounted.
Routers are imported only when enabled, so a slice does not load the libraries of the routers it leaves out
(matplotlib and SciPy for charts, for instance).
"""
from __future__ import annotations

import importlib
from types import ModuleType

# Router module name -> what it serves. Every module here exposes a `router` attribute.
OPTIONAL_ROUTERS: dict[str, str] = {
    "exports": "POST /internal/exports (slide / poster to PNG, PDF, PPTX)",
    "thumbnails": "POST /internal/thumbnails",
    "renditions": "POST /internal/slides/render|measure, /internal/charts/render",
    "proteins": "POST /internal/proteins/render",
    "documents": "POST /internal/pdf/text",
    "charts": "POST /chart/{type}/base64",
    "chart_export_job": "POST /chart/export-job (graph and dataset exports)",
    "image_processing": "POST /process",
}

# Routers whose code draws matplotlib charts, so the bundled chart fonts must be registered when one of them is mounted.
CHART_ROUTERS = frozenset({"charts", "chart_export_job", "renditions"})


class UnknownRouterError(ValueError):
    pass


def parse_enabled_routers(value: str) -> list[str]:
    """`"all"` (or empty) -> every optional router; otherwise the comma-separated names, in the order of OPTIONAL_ROUTERS."""
    names = [n.strip().lower() for n in value.split(",") if n.strip()]
    if not names or "all" in names:
        return list(OPTIONAL_ROUTERS)
    unknown = [n for n in names if n not in OPTIONAL_ROUTERS]
    if unknown:
        raise UnknownRouterError(
            f"ENABLED_ROUTERS names unknown router(s) {unknown}; valid names: all, {', '.join(OPTIONAL_ROUTERS)}"
        )
    return [n for n in OPTIONAL_ROUTERS if n in names]


def load_router_module(name: str) -> ModuleType:
    return importlib.import_module(f"app.routers.{name}")
