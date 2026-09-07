"""Strategy interface for assembling a final export file from rendered slides.

Concrete implementations (PdfExporter, PptxExporter, ImageExporter) are registered in
`app.services.export.registry.EXPORTERS` keyed by `ExportFormat` — adding a new export
format later means adding one entry there, not touching `app.routers.exports`.

Mirrors node-microservice's exporters, which each return `{buffer, contentType, extension}`
(see pdfExporter.js/pptxExporter.js/imageExporter.js) rather than a fixed content-type per
exporter class, since e.g. the image exporter's extension/content-type depends on the
request's `imgFormat` option, not on which exporter ran.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from app.interfaces.renderer_port import RenderResult


class ExportContext(BaseModel):
    job_id: str
    watermark: bool = False
    img_format: str = "PNG"


class ExportedFile(BaseModel):
    buffer: bytes
    content_type: str
    extension: str


@runtime_checkable
class Exporter(Protocol):
    async def assemble(self, result: RenderResult, ctx: ExportContext) -> ExportedFile:
        """Turns rendered slides into the final file's bytes (a PDF, a PPTX zip, or a PNG/ZIP)."""
        ...
