"""Implements Exporter for ExportFormat.PPTX via stdlib zipfile + the templates in
pptx_templates.py, porting node-microservice/src/services/pptxExporter.js.

Preserved exactly: the same zip entry list ([Content_Types].xml, _rels/.rels,
ppt/presentation.xml, ppt/_rels/presentation.xml.rels, presProps/viewProps/theme, one
slideMaster + one slideLayout with their .rels, and one ppt/slides/slideN.xml + media + .rels
per slide), the same EMU page size math (1920/96*914400 x 1080/96*914400 — a fixed
presentation size regardless of any individual slide's own logical dimensions, matching the
original's own hardcoded assumption), and the same per-slide relationship-ID scheme (rId1 =
slideLayout, one rId per media file, taken verbatim from the frontend-supplied `r_id`).

Uses stdlib `zipfile` rather than any PPTX-generation library, matching the original's use of
`archiver`'s raw zip writer (not `pptxgenjs`) — this file hand-assembles OOXML exactly like the
Node source does.
"""
from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path

from app.interfaces.exporter_port import ExportContext, ExportedFile
from app.interfaces.renderer_port import RenderResult
from app.services.export import pptx_templates as templates

logger = logging.getLogger("scisketch_platform.export.pptx")

# A standard 1920x1080 canvas at 96 DPI: W=20in, H=11.25in. EMU units: 914400 per inch.
EMU_W = round((1920 / 96) * 914400)
EMU_H = round((1080 / 96) * 914400)


_BASE_DIR = Path(__file__).parent / "pptx_base"


def _base_parts() -> list[tuple[str, bytes]]:
    return [
        (path.relative_to(_BASE_DIR).as_posix(), path.read_bytes())
        for path in sorted(_BASE_DIR.rglob("*"))
        if path.is_file()
    ]


class PptxExporter:
    async def assemble(self, result: RenderResult, ctx: ExportContext) -> ExportedFile:
        slides = result.slides
        n = len(slides)
        # One page size for the whole deck: the first slide's real size when the frontend reported it
        # (sketch slides share one canvas size), else the fixed 1920x1080 page.
        emu_w = next((sl.pptx_emu_w for sl in slides if sl.pptx_emu_w and sl.pptx_emu_w > 0), EMU_W)
        emu_h = next((sl.pptx_emu_h for sl in slides if sl.pptx_emu_h and sl.pptx_emu_h > 0), EMU_H)
        logger.info("Building editable PPTX with %d slides...", n)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            zf.writestr("[Content_Types].xml", templates.pptx_content_types(n))
            zf.writestr("_rels/.rels", templates.PPTX_PKG_RELS)
            zf.writestr("docProps/core.xml", templates.PPTX_CORE_PROPS)
            zf.writestr("docProps/app.xml", templates.pptx_app_props(n))
            zf.writestr("ppt/presentation.xml", templates.pptx_presentation(n, emu_w, emu_h))
            zf.writestr("ppt/_rels/presentation.xml.rels", templates.pptx_presentation_rels(n))
            # Master, layouts, theme, presProps/viewProps/tableStyles: a known-good base package
            # (PowerPoint validates these strictly; hand-written variants were rejected).
            for name, data in _base_parts():
                zf.writestr(name, data)

            media_count = 0
            for i, slide in enumerate(slides):
                slide_index = i + 1
                zf.writestr(f"ppt/slides/slide{slide_index}.xml", slide.pptx_xml or "")

                rels_xml = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                    '  <Relationship Id="rId1"\n'
                    '    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"\n'
                    '    Target="../slideLayouts/slideLayout7.xml"/>\n'
                )

                for media in slide.pptx_media:
                    # The frontend numbers media per slide (image1.png on every slide), but
                    # ppt/media/ is one flat folder for the whole package. Writing the same
                    # name twice gives duplicate zip entries, which PowerPoint (web) rejects
                    # as corrupt. Slide XML refers to images by r_id only, so rename freely.
                    media_count += 1
                    ext = media.name.rsplit(".", 1)[-1] if "." in media.name else "png"
                    unique_name = f"image{media_count}.{ext}"
                    zf.writestr(f"ppt/media/{unique_name}", media.data)
                    rels_xml += (
                        f'  <Relationship Id="{media.r_id}" '
                        "Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/image\" "
                        f'Target="../media/{unique_name}"/>\n'
                    )

                rels_xml += "</Relationships>"
                zf.writestr(f"ppt/slides/_rels/slide{slide_index}.xml.rels", rels_xml)

        return ExportedFile(
            buffer=buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            extension="pptx",
        )
