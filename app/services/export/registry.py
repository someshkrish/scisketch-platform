"""Strategy + Registry: maps an ExportFormat to its Exporter implementation."""
from __future__ import annotations

from app.interfaces.exporter_port import Exporter
from app.schemas.enums import ExportFormat
from app.services.export.image_exporter import ImageExporter
from app.services.export.pdf_exporter import PdfExporter
from app.services.export.pptx_exporter import PptxExporter

_image_exporter = ImageExporter()

EXPORTERS: dict[ExportFormat, Exporter] = {
    ExportFormat.PDF: PdfExporter(),
    ExportFormat.PPTX: PptxExporter(),
    ExportFormat.PNG: _image_exporter,
    ExportFormat.IMAGES: _image_exporter,
}
