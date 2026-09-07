"""DI seam for RendererPort — tests override this via FastAPI's dependency_overrides with a
FakeRenderer instead of mocking Playwright internals."""
from __future__ import annotations

from fastapi import Depends

from app.config import Settings, get_settings
from app.interfaces.renderer_port import RendererPort
from app.services.rendering.playwright_renderer import PlaywrightRenderer


def get_renderer(settings: Settings = Depends(get_settings)) -> RendererPort:
    return PlaywrightRenderer(settings)
