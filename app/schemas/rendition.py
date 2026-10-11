"""Request shapes for the synchronous render endpoints used by Spring's import feature
(POST /internal/slides/render and POST /internal/charts/render).

Closed models: Spring is the only caller and these shapes are fixed, so they validate strictly.
`dpi` is bounded to the same ceiling as export (600, `ExportOptions.dpi`); Spring additionally
clamps it to the caller's plan before it ever reaches here, so this bound is the safety net, not
the policy.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SlideRenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # A scene graph holding the slide to render (Spring sends the full scene graph or just the one layer).
    sceneGraph: dict[str, Any]
    slideId: str = Field(min_length=1)
    # 96 dpi = the slide at its native pixel size; 300 = 3.125x. 48 gives the 0.5x preview size.
    dpi: float = Field(default=96, gt=0, le=600)


class ChartRenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chartType: str = Field(min_length=1)
    # Exactly the body the /chart/{type}/base64 endpoint takes (see ChartRequestEnvelope).
    body: dict[str, Any]
    dpi: int = Field(default=150, ge=72, le=600)
    # Draw on a figure this many inches wide / high instead of the builder's own size (a lone width keeps its proportions), so text keeps its real
    # point size when the picture is placed at that size; and optionally leave the title out. Unset = exactly as before.
    figWidthIn: float | None = Field(default=None, ge=2, le=20)
    figHeightIn: float | None = Field(default=None, ge=2, le=20)
    showTitle: bool = True


class SlideMeasureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Same inputs as a slide render, minus the resolution: measurements are in canvas px.
    sceneGraph: dict[str, Any]
    slideId: str = Field(min_length=1)
