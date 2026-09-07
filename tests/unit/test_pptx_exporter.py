"""Tests for PptxExporter -- porting pptxExporter.js. Builds a synthetic RenderResult of
pptx-mode slides and asserts the produced zip's entry list matches the OOXML package layout
the Node source produces exactly."""
from __future__ import annotations

import io
import zipfile

from app.interfaces.exporter_port import ExportContext
from app.interfaces.renderer_port import RenderedSlide, RenderResult
from app.services.export.pptx_exporter import PptxExporter


async def test_pptx_zip_contains_exact_expected_entry_set():
    slides = [
        RenderedSlide(
            slide_id="slide-1",
            title="Slide 1",
            logical_width=1920,
            logical_height=1080,
            pptx_xml="<p:sld/>",
            pptx_media=[],
        ),
        RenderedSlide(
            slide_id="slide-2",
            title="Slide 2",
            logical_width=1920,
            logical_height=1080,
            pptx_xml="<p:sld/>",
            pptx_media=[],
        ),
    ]
    result = RenderResult(slides=slides)
    ctx = ExportContext(job_id="job-1", watermark=False, img_format="PNG")

    exported = await PptxExporter().assemble(result, ctx)

    assert exported.extension == "pptx"
    assert exported.content_type == (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )

    with zipfile.ZipFile(io.BytesIO(exported.buffer)) as zf:
        names = set(zf.namelist())

    expected = {
        "[Content_Types].xml",
        "_rels/.rels",
        "ppt/presentation.xml",
        "ppt/_rels/presentation.xml.rels",
        "ppt/presProps.xml",
        "ppt/viewProps.xml",
        "ppt/theme/theme1.xml",
        "ppt/slideMasters/slideMaster1.xml",
        "ppt/slideMasters/_rels/slideMaster1.xml.rels",
        "ppt/slideLayouts/slideLayout1.xml",
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
        "ppt/slides/slide1.xml",
        "ppt/slides/_rels/slide1.xml.rels",
        "ppt/slides/slide2.xml",
        "ppt/slides/_rels/slide2.xml.rels",
    }

    assert names == expected


async def test_pptx_slide_xml_and_media_are_written_with_relationships():
    from app.interfaces.renderer_port import PptxMediaFile

    slides = [
        RenderedSlide(
            slide_id="slide-1",
            title="Slide 1",
            logical_width=1920,
            logical_height=1080,
            pptx_xml="<p:sld>hello</p:sld>",
            pptx_media=[PptxMediaFile(name="image1.png", r_id="rId2", data=b"\x89PNGfake")],
        ),
    ]
    result = RenderResult(slides=slides)
    ctx = ExportContext(job_id="job-2", watermark=False, img_format="PNG")

    exported = await PptxExporter().assemble(result, ctx)

    with zipfile.ZipFile(io.BytesIO(exported.buffer)) as zf:
        assert zf.read("ppt/slides/slide1.xml").decode() == "<p:sld>hello</p:sld>"
        assert zf.read("ppt/media/image1.png") == b"\x89PNGfake"
        rels = zf.read("ppt/slides/_rels/slide1.xml.rels").decode()
        assert 'Id="rId1"' in rels
        assert "slideLayout1.xml" in rels
        assert 'Id="rId2"' in rels
        assert "../media/image1.png" in rels
