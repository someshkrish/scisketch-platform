import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.routers import OPTIONAL_ROUTERS, UnknownRouterError, parse_enabled_routers

ROOT = Path(__file__).resolve().parents[2]


def test_all_and_empty_mount_every_router():
    assert parse_enabled_routers("all") == list(OPTIONAL_ROUTERS)
    assert parse_enabled_routers("") == list(OPTIONAL_ROUTERS)
    assert parse_enabled_routers("exports, all") == list(OPTIONAL_ROUTERS)


def test_subset_is_trimmed_case_insensitive_and_ordered():
    assert parse_enabled_routers(" Thumbnails ,exports") == ["exports", "thumbnails"]


def test_unknown_router_name_is_rejected():
    with pytest.raises(UnknownRouterError, match="exportz"):
        parse_enabled_routers("exports,exportz")


def _openapi_paths_and_modules(enabled: str) -> tuple[list[str], list[str]]:
    code = (
        "import json, sys\n"
        "from app.main import app\n"
        "heavy = [m for m in ('matplotlib', 'scipy', 'pandas', 'seaborn') if m in sys.modules]\n"
        "print(json.dumps([sorted(app.openapi()['paths']), heavy]))\n"
    )
    env = {**os.environ, "ENABLED_ROUTERS": enabled, "BROWSER_PRELOAD": "false"}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_export_only_serves_exports_and_health_without_chart_libraries():
    paths, heavy = _openapi_paths_and_modules("exports")
    assert paths == ["/", "/health", "/internal/exports"]
    assert heavy == []


def test_all_serves_every_route_family():
    paths, _ = _openapi_paths_and_modules("all")
    for expected in ("/internal/exports", "/internal/thumbnails", "/internal/slides/render", "/chart/{chart_type}/base64", "/process"):
        assert expected in paths
