"""DI seam for ProteinRenderer: tests override it via dependency_overrides with a fake instead of launching Chromium."""
from __future__ import annotations

from fastapi import Depends

from app.config import Settings, get_settings
from app.services.rendering.protein_renderer import ProteinRenderer


def get_protein_renderer(settings: Settings = Depends(get_settings)) -> ProteinRenderer:
    return ProteinRenderer(settings)
