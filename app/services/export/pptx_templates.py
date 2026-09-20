"""Package-level OOXML parts for PPTX export. The master, layouts, theme, presProps, viewProps
and tableStyles are static files under pptx_base/ (taken from a package PowerPoint opens);
only the parts that depend on slide count / page size are generated here."""
from __future__ import annotations

_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CT = "application/vnd.openxmlformats-officedocument.presentationml"


def pptx_content_types(n: int) -> str:
    layouts = "".join(
        f'<Override PartName="/ppt/slideLayouts/slideLayout{i}.xml" ContentType="{_CT}.slideLayout+xml"/>'
        for i in range(1, 12)
    )
    slides = "".join(
        f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="{_CT}.slide+xml"/>'
        for i in range(1, n + 1)
    )
    return (
        _XML
        + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Default Extension="jpg" ContentType="image/jpeg"/>'
        '<Default Extension="jpeg" ContentType="image/jpeg"/>'
        f'<Override PartName="/ppt/presentation.xml" ContentType="{_CT}.presentation.main+xml"/>'
        f'<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="{_CT}.slideMaster+xml"/>'
        f'<Override PartName="/ppt/presProps.xml" ContentType="{_CT}.presProps+xml"/>'
        f'<Override PartName="/ppt/viewProps.xml" ContentType="{_CT}.viewProps+xml"/>'
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
        f'<Override PartName="/ppt/tableStyles.xml" ContentType="{_CT}.tableStyles+xml"/>'
        + layouts
        + slides
        + '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        "</Types>"
    )


PPTX_PKG_RELS = (
    _XML
    + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
    '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
    "</Relationships>"
)

PPTX_CORE_PROPS = (
    _XML
    + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
    "<dc:title>SciSketch slides</dc:title><dc:creator>SciSketch</dc:creator>"
    "<cp:lastModifiedBy>SciSketch</cp:lastModifiedBy><cp:revision>1</cp:revision>"
    '<dcterms:created xsi:type="dcterms:W3CDTF">2026-01-01T00:00:00Z</dcterms:created>'
    '<dcterms:modified xsi:type="dcterms:W3CDTF">2026-01-01T00:00:00Z</dcterms:modified>'
    "</cp:coreProperties>"
)


def pptx_app_props(n: int) -> str:
    return (
        _XML
        + '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
        'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
        f"<Application>SciSketch</Application><Slides>{n}</Slides><AppVersion>16.0000</AppVersion></Properties>"
    )


def pptx_presentation(n: int, emu_w: int, emu_h: int) -> str:
    ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{10 + i}"/>' for i in range(n))
    return (
        _XML
        + '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        f'xmlns:r="{_REL}" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f"<p:sldIdLst>{ids}</p:sldIdLst>"
        f'<p:sldSz cx="{emu_w}" cy="{emu_h}"/><p:notesSz cx="6858000" cy="9144000"/>'
        '<p:defaultTextStyle><a:defPPr><a:defRPr lang="en-US"/></a:defPPr>'
        '<a:lvl1pPr marL="0" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1">'
        '<a:defRPr sz="1800" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill>'
        '<a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl1pPr>'
        "</p:defaultTextStyle></p:presentation>"
    )


def pptx_presentation_rels(n: int) -> str:
    slides = "".join(
        f'<Relationship Id="rId{10 + i}" Type="{_REL}/slide" Target="slides/slide{i + 1}.xml"/>' for i in range(n)
    )
    return (
        _XML
        + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{_REL}/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
        f'<Relationship Id="rId3" Type="{_REL}/presProps" Target="presProps.xml"/>'
        f'<Relationship Id="rId4" Type="{_REL}/viewProps" Target="viewProps.xml"/>'
        f'<Relationship Id="rId5" Type="{_REL}/theme" Target="theme/theme1.xml"/>'
        f'<Relationship Id="rId6" Type="{_REL}/tableStyles" Target="tableStyles.xml"/>'
        + slides
        + "</Relationships>"
    )
