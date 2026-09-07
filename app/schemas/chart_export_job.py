"""Port of graphs.py's /chart/export-job request shape.

`options` stays `dict[str, Any]` deliberately — its shape differs completely between `csv`
(columns/data/name) and `png`/`jpeg` (key/dpi/colorSpace/filename), and Spring's ExportService
passes `exportOptions` through as an arbitrary `Map<String,Object>` it never fully validates
itself either.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.enums import ChartExportFormat


class ChartExportJobRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    jobId: str = Field(min_length=1)
    format: ChartExportFormat = ChartExportFormat.PNG

    @field_validator("format", mode="before")
    @classmethod
    def _lowercase_format(cls, v):
        # Matches graphs.py's `payload.get("format", "png").lower()` exactly.
        return v.lower() if isinstance(v, str) else v
    options: dict[str, Any] = Field(default_factory=dict)
    callbackUrl: str | None = None
    callbackToken: str | None = None
    bucket: str = "sketch-download"
