"""Port of graphs.py's run_async_export.

Kept as the same fire-and-forget shape as the original (no retry/persistence) — see the
migration plan's Open Decisions on why a durable task queue is deliberately out of scope here.
FastAPI `BackgroundTasks` is the same-process equivalent of Flask's raw `threading.Thread`.

IMPORTANT: this route has no inbound auth header (confirmed: AnalyticsController-adjacent
ExportService.java sends no token to /chart/export-job, only an in-body `callbackToken` used
OUTBOUND). The outbound callback must use the body-supplied token, not this service's own
`EXPORT_CALLBACK_TOKEN` setting — they can legitimately differ.
"""
from __future__ import annotations

import csv
import io
import urllib.parse
from typing import Any

from PIL import Image

from app.config import Settings
from app.interfaces.storage_backend import StorageBackend
from app.schemas.callback import ExportCallbackPayload, ExportResult
from app.schemas.enums import ChartExportFormat, JobStatus
from app.services.callbacks.callback_client import report_progress
from app.services.storage.factory import safe_segment


def _safe_name(name: str | None) -> str:
    return safe_segment(name, "file")


async def run_export_job(
    *,
    job_id: str,
    fmt: ChartExportFormat,
    options: dict[str, Any],
    callback_url: str | None,
    callback_token: str | None,
    bucket: str,
    settings: Settings,
    backend: StorageBackend,
) -> None:
    try:
        if fmt == ChartExportFormat.CSV:
            name = options.get("name", "dataset")
            columns = options.get("columns", [])
            data = options.get("data", [])

            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(columns)
            for row in data:
                writer.writerow([row.get(col, "") for col in columns])
            csv_bytes = buf.getvalue().encode("utf-8")

            filename = f"{_safe_name(name)}.csv"
            s3_key = f"exports/{job_id}/{filename}"
            backend.save(bucket=bucket, key=s3_key, data=csv_bytes, content_type="text/csv")

            await report_progress(
                callback_url,
                ExportCallbackPayload(
                    jobId=job_id,
                    status=JobStatus.COMPLETED,
                    result=ExportResult(
                        s3Key=s3_key, filename=filename, contentType="text/csv", sizeBytes=len(csv_bytes)
                    ),
                ).model_dump(exclude_none=True),
                token=callback_token,
            )

        elif fmt in (ChartExportFormat.PNG, ChartExportFormat.JPEG):
            key = options.get("key")
            dpi = int(options.get("dpi", 150))
            color_space = options.get("colorSpace", "RGB (Screen)")
            filename_base = options.get("filename", "graph")

            if not key:
                raise ValueError("Missing key in options for graph export")

            if "key=" in key:
                key = key.split("key=")[1]
            key = urllib.parse.unquote(key)

            img_bytes = backend.load(bucket=settings.S3_BUCKET, key=key)
            img = Image.open(io.BytesIO(img_bytes))

            scale = float(dpi) / 150.0
            if scale != 1.0:
                new_size = (int(img.width * scale), int(img.height * scale))
                img = img.resize(new_size, Image.Resampling.LANCZOS)

            is_png = fmt == ChartExportFormat.PNG
            save_fmt = "PNG" if is_png else "JPEG"
            mimetype = "image/png" if is_png else "image/jpeg"
            ext = "png" if is_png else "jpg"

            if save_fmt == "JPEG" and img.mode in ("RGBA", "LA", "P"):
                background = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode == "P":
                    img = img.convert("RGBA")
                background.paste(img, mask=img.split()[3] if img.mode == "RGBA" else img.split()[1])
                img = background

            if color_space == "Grayscale":
                img = img.convert("L")
            elif img.mode != "RGB" and save_fmt == "JPEG":
                img = img.convert("RGB")

            out_buf = io.BytesIO()
            img.save(out_buf, format=save_fmt, dpi=(dpi, dpi))
            out_bytes = out_buf.getvalue()

            filename = f"{_safe_name(filename_base)}.{ext}"
            s3_key = f"exports/{job_id}/{filename}"
            backend.save(bucket=bucket, key=s3_key, data=out_bytes, content_type=mimetype)

            await report_progress(
                callback_url,
                ExportCallbackPayload(
                    jobId=job_id,
                    status=JobStatus.COMPLETED,
                    result=ExportResult(
                        s3Key=s3_key, filename=filename, contentType=mimetype, sizeBytes=len(out_bytes)
                    ),
                ).model_dump(exclude_none=True),
                token=callback_token,
            )
        else:
            raise ValueError(f"Unsupported format: {fmt}")

    except Exception as exc:  # noqa: BLE001 - mirrors graphs.py's broad except -> FAILED callback
        await report_progress(
            callback_url,
            ExportCallbackPayload(jobId=job_id, status=JobStatus.FAILED, error=str(exc)).model_dump(
                exclude_none=True
            ),
            token=callback_token,
        )
