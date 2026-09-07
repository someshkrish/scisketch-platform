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

from app.interfaces.exporter_port import ExportContext, ExportedFile
from app.interfaces.renderer_port import RenderResult
from app.services.export import pptx_templates as templates

logger = logging.getLogger("scisketch_platform.export.pptx")

# A standard 1920x1080 canvas at 96 DPI: W=20in, H=11.25in. EMU units: 914400 per inch.
EMU_W = round((1920 / 96) * 914400)
EMU_H = round((1080 / 96) * 914400)


class PptxExporter:
    async def assemble(self, result: RenderResult, ctx: ExportContext) -> ExportedFile:
        slides = result.slides
        n = len(slides)
        logger.info("Building editable PPTX with %d slides...", n)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            zf.writestr("[Content_Types].xml", templates.pptx_content_types(n))
            zf.writestr("_rels/.rels", templates.PPTX_PKG_RELS)
            zf.writestr("ppt/presentation.xml", templates.pptx_presentation(n, EMU_W, EMU_H))
            zf.writestr("ppt/_rels/presentation.xml.rels", templates.pptx_presentation_rels(n))
            zf.writestr("ppt/presProps.xml", templates.PPTX_PRESPROPS)
            zf.writestr("ppt/viewProps.xml", templates.PPTX_VIEWPROPS)
            zf.writestr("ppt/theme/theme1.xml", templates.PPTX_THEME)
            zf.writestr("ppt/slideMasters/slideMaster1.xml", templates.pptx_slide_master(EMU_W, EMU_H))
            zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", templates.PPTX_SLIDE_MASTER_RELS)
            zf.writestr("ppt/slideLayouts/slideLayout1.xml", templates.pptx_slide_layout(EMU_W, EMU_H))
            zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", templates.PPTX_SLIDE_LAYOUT_RELS)

            for i, slide in enumerate(slides):
                slide_index = i + 1
                zf.writestr(f"ppt/slides/slide{slide_index}.xml", slide.pptx_xml or "")

                rels_xml = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
                    '  <Relationship Id="rId1"\n'
                    '    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"\n'
                    '    Target="../slideLayouts/slideLayout1.xml"/>\n'
                )

                for media in slide.pptx_media:
                    zf.writestr(f"ppt/media/{media.name}", media.data)
                    rels_xml += (
                        f'  <Relationship Id="{media.r_id}" '
                        "Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/image\" "
                        f'Target="../media/{media.name}"/>\n'
                    )

                rels_xml += "</Relationships>"
                zf.writestr(f"ppt/slides/_rels/slide{slide_index}.xml.rels", rels_xml)

        return ExportedFile(
            buffer=buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            extension="pptx",
        )
