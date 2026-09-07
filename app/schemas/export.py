"""Direct port of node-microservice/src/schemas/exportSchema.js (Zod) to Pydantic.

Closed model — Spring is the only caller and its request shape is fixed (ExportService.java),
so this can validate strictly. `ExportOptions` keeps `extra="allow"` specifically because the
original Zod schema used `.passthrough()` there — a deliberate pass-through zone, not an
oversight, preserved as-is.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.enums import ExportFormat


class ExportOptions(BaseModel):
    model_config = ConfigDict(extra="allow")

    dpi: float = Field(default=150, gt=0, le=600)
    colorSpace: str = "RGB (Screen)"
    imgFormat: str = "PNG"
    pdfQuality: float | None = None
    # Phase 4d (ported verbatim from exportSchema.js's comment): decided server-side in Spring
    # from the caller's entitlement, arrives over the internal-token hop. A security-relevant
    # flag belongs in the validated contract, not as an undeclared extra that happens to
    # survive. Defaults false so an older/other caller can never accidentally produce
    # unmarked exports by omission.
    watermark: bool = False


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jobId: str = Field(min_length=1)
    sketchId: str = Field(min_length=1)
    sceneGraph: dict[str, Any]
    format: ExportFormat
    slideIds: list[str] = Field(min_length=1, max_length=50)
    options: ExportOptions = Field(default_factory=ExportOptions)
    callbackUrl: str | None = None

    @field_validator("callbackUrl")
    @classmethod
    def _callback_url_must_be_absolute(cls, v: str | None) -> str | None:
        if v is not None and not (v.startswith("http://") or v.startswith("https://")):
            raise ValueError("callbackUrl must be an absolute http(s) URL")
        return v
