"""Port of node-microservice's manual thumbnail request check (thumbnailRoutes.js).

Node validated only truthiness, not URL format, for callbackUrl here — kept identical
(no HttpUrl upgrade) since Node never enforced that and Spring always sends a well-formed
value anyway, but a stricter check here would be a behavior change with no wire benefit.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ThumbnailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sketchId: str = Field(min_length=1)
    userId: str = Field(min_length=1)
    sceneGraph: dict[str, Any]
    callbackUrl: str = Field(min_length=1)
    customKey: str | None = None
