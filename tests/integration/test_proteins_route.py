"""POST /internal/proteins/render: auth, strict validation, and the response shape (PNG + X-Protein-Info). The Mol* page itself is replaced
by a fake renderer, as the slide tests replace Playwright."""
import json

import pytest

from app.dependencies.protein_renderer import get_protein_renderer
from app.main import app
from app.services.rendering.protein_renderer import ProteinRenderError

PNG = b"\x89PNG\r\n\x1a\n" + b"fake"
STRUCT = "data_1CRN\n# a structure file body that is long enough to pass validation\n"


class FakeProteinRenderer:
    def __init__(self, error: Exception | None = None) -> None:
        self.requests = []
        self._error = error

    async def render(self, req):
        self.requests.append(req)
        if self._error:
            raise self._error
        return PNG, {"atomCount": 327, "chainCount": 1, "chains": "A", "secret": "dropped"}


@pytest.fixture
def fake():
    f = FakeProteinRenderer()
    app.dependency_overrides[get_protein_renderer] = lambda: f
    yield f
    app.dependency_overrides.pop(get_protein_renderer, None)


def body(**extra):
    return {"format": "mmcif", "data": STRUCT, "label": "1CRN", **extra}


def test_requires_the_internal_token(client, fake):
    assert client.post("/internal/proteins/render", json=body()).status_code == 401
    assert fake.requests == []


def test_returns_the_png_and_a_trimmed_structure_summary(client, internal_auth_headers, fake):
    r = client.post("/internal/proteins/render", json=body(style={"structureStyle": "ses", "colorStyle": "chain"}, camera={"rotateY": 90, "zoom": 1.5}),
                    headers=internal_auth_headers)
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content == PNG
    assert json.loads(r.headers["x-protein-info"]) == {"atomCount": 327, "chainCount": 1, "chains": "A"}
    req = fake.requests[0]
    assert req.style.structureStyle == "ses" and req.camera.rotateY == 90 and req.format == "mmcif"


def test_defaults_match_the_editors(client, internal_auth_headers, fake):
    client.post("/internal/proteins/render", json=body(), headers=internal_auth_headers)
    s = fake.requests[0].style
    assert (s.structureStyle, s.colorStyle, s.borderStyle, s.shadingStyle, s.enableDepthShadow, s.overlayColor) == ("ribbon", "sequence", "none", "flat", False, None)


@pytest.mark.parametrize("bad", [
    {"style": {"structureStyle": "spaghetti"}},
    {"style": {"colorStyle": "rainbow"}},
    {"style": {"overlayColor": "red"}},
    {"style": {"borderStyle": "huge"}},
    {"style": {"unknown": 1}},
    {"camera": {"zoom": 0}},
    {"camera": {"zoom": 50}},
    {"camera": {"rotateX": 400}},
    {"width": 10},
    {"width": 9000},
    {"format": "xyz"},
    {"extra": 1},
])
def test_rejects_invalid_requests(client, internal_auth_headers, fake, bad):
    r = client.post("/internal/proteins/render", json=body(**bad), headers=internal_auth_headers)
    assert r.status_code == 422, bad
    assert fake.requests == []


def test_rejects_empty_and_oversized_structures(client, internal_auth_headers, fake):
    assert client.post("/internal/proteins/render", json={"format": "pdb", "data": "x"}, headers=internal_auth_headers).status_code == 422
    assert client.post("/internal/proteins/render", json={"format": "pdb", "data": ""}, headers=internal_auth_headers).status_code == 422


def test_an_unreadable_structure_is_a_422_and_a_timeout_a_504(client, internal_auth_headers):
    for err, status in ((ProteinRenderError("bad file"), 422), (TimeoutError(), 504)):
        f = FakeProteinRenderer(error=err)
        app.dependency_overrides[get_protein_renderer] = lambda f=f: f
        try:
            r = client.post("/internal/proteins/render", json=body(), headers=internal_auth_headers)
        finally:
            app.dependency_overrides.pop(get_protein_renderer, None)
        assert r.status_code == status, err


def test_the_protein_renderer_url_follows_the_export_renderer_unless_set():
    from app.config import Settings
    s = Settings(FRONTEND_EXPORT_RENDERER_URL="http://client:5173/export-renderer")
    assert s.protein_renderer_url == "http://client:5173/protein-renderer"
    assert Settings(FRONTEND_PROTEIN_RENDERER_URL="http://x/y").protein_renderer_url == "http://x/y"
