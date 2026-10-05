"""Request shape for POST /internal/proteins/render (Spring's MCP protein tools).

Closed and strictly bounded: Spring is the only caller, validates and downloads the structure itself, and the style keys are exactly the
ones the PDB builder offers (scisketch-client/src/features/pdb/proteinStyleOptions.js). This is the safety net, not the policy.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StructureStyle = Literal[
    "ribbon", "tube", "trace", "lines", "licorice", "ball-stick",
    "vdw", "sas", "ses", "quick-surface", "contact-surface",
]
ColorStyle = Literal[
    "uniform", "sequence", "secondary-str", "hydrophobicity", "temperature", "molecule", "chain", "element", "residue",
]
BorderStyle = Literal["none", "thin", "thick"]
ShadingStyle = Literal["flat", "toon"]

MAX_STRUCTURE_CHARS = 40_000_000


class ProteinStyle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    structureStyle: StructureStyle = "ribbon"
    colorStyle: ColorStyle = "sequence"
    overlayColor: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    borderStyle: BorderStyle = "none"
    shadingStyle: ShadingStyle = "flat"
    enableDepthShadow: bool = False


class ProteinCamera(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rotateX: float = Field(default=0, ge=-360, le=360)
    rotateY: float = Field(default=0, ge=-360, le=360)
    rotateZ: float = Field(default=0, ge=-360, le=360)
    zoom: float = Field(default=1, ge=0.2, le=5)


class ProteinRenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["pdb", "mmcif"]
    data: str = Field(min_length=20, max_length=MAX_STRUCTURE_CHARS)   # the structure file's text
    label: str = Field(default="structure", min_length=1, max_length=120)
    style: ProteinStyle = ProteinStyle()
    camera: ProteinCamera = ProteinCamera()
    width: int = Field(default=1200, ge=128, le=3000)
    height: int = Field(default=1200, ge=128, le=3000)
    transparent: bool = False
