"""Port of scisketch-utils' /process request/response (app/routes/image_processing.py)."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ProcessImageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    # Flask defaulted this in code (`data.get("pdbId", "unknown")`), not via a Pydantic
    # default, because it read from a raw dict. Same default is applied here.
    pdbId: str | None = None


class ProcessImageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = "success"
    original_key: str
    original_size: int
    thumb_md_key: str
    thumb_md_size: int
    thumb_sm_key: str
    thumb_sm_size: int
    pdbId: str
