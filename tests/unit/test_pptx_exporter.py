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

    expected_core = {
        "[Content_Types].xml",
        "_rels/.rels",
        "docProps/core.xml",
        "docProps/app.xml",
        "ppt/presentation.xml",
        "ppt/_rels/presentation.xml.rels",
        "ppt/presProps.xml",
        "ppt/viewProps.xml",
        "ppt/tableStyles.xml",
        "ppt/theme/theme1.xml",
        "ppt/slideMasters/slideMaster1.xml",
        "ppt/slideMasters/_rels/slideMaster1.xml.rels",
        "ppt/slideLayouts/slideLayout7.xml",
        "ppt/slideLayouts/_rels/slideLayout7.xml.rels",
        "ppt/slides/slide1.xml",
        "ppt/slides/_rels/slide1.xml.rels",
        "ppt/slides/slide2.xml",
        "ppt/slides/_rels/slide2.xml.rels",
    }
    expected = expected_core
    assert expected_core <= names
    names = expected_core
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
        assert "slideLayout7.xml" in rels
        assert 'Id="rId2"' in rels
        assert "../media/image1.png" in rels


def _sld_size(buffer: bytes) -> tuple[int, int]:
    import re

    pres = zipfile.ZipFile(io.BytesIO(buffer)).read("ppt/presentation.xml").decode()
    m = re.search(r'<p:sldSz cx="(\d+)" cy="(\d+)"', pres)
    return int(m.group(1)), int(m.group(2))


async def _export(slides):
    ctx = ExportContext(job_id="job-1", watermark=False, img_format="PNG")
    return await PptxExporter().assemble(RenderResult(slides=slides), ctx)


def _slide(**extra):
    return RenderedSlide(slide_id="s", title="s", logical_width=1920, logical_height=1080,
                         pptx_xml="<p:sld/>", pptx_media=[], **extra)


async def test_page_size_follows_the_slide_size_the_frontend_reported():
    """A 960x672 sketch must produce a 10x7in deck, not the fixed 20x11.25in page (which left the
    content in the top-left corner of a much larger blank slide)."""
    exported = await _export([_slide(pptx_emu_w=9144000, pptx_emu_h=6400800)])
    assert _sld_size(exported.buffer) == (9144000, 6400800)


async def test_page_size_falls_back_to_the_fixed_1920x1080_page_when_not_reported():
    exported = await _export([_slide()])
    assert _sld_size(exported.buffer) == (18288000, 10287000)


async def test_page_size_ignores_nonsensical_reported_values():
    exported = await _export([_slide(pptx_emu_w=0, pptx_emu_h=-5)])
    assert _sld_size(exported.buffer) == (18288000, 10287000)
