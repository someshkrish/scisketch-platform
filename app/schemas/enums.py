"""Wire-format enums — values match the exact strings Spring/Node/Flask already send/expect."""
from enum import StrEnum


class ExportFormat(StrEnum):
    PDF = "pdf"
    PPTX = "pptx"
    PNG = "png"
    IMAGES = "images"


class ChartExportFormat(StrEnum):
    """Format values accepted by /chart/export-job — a different set than ExportFormat."""

    CSV = "csv"
    PNG = "png"
    JPEG = "jpeg"


class JobStatus(StrEnum):
    """Values sent in callback payloads. Spring compares these case-insensitively (confirmed:
    InternalCallbackController upper-cases before comparing), which is why Node's original
    code could get away with sending lowercase for exports and uppercase for thumbnails. This
    service standardizes on the uppercase form everywhere (matching scisketch-utils'
    run_async_export convention) rather than carrying that inconsistency forward."""

    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
