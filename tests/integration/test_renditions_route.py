"""POST /internal/slides/render and POST /internal/charts/render: auth, validation, and that the
requested dpi really reaches the renderer / the chart builders."""
import io

from PIL import Image

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
BAR = {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]}


def _png_width(content: bytes) -> int:
    with Image.open(io.BytesIO(content)) as img:
        return img.size[0]


# ---- charts ----------------------------------------------------------------------------

def test_chart_render_requires_the_internal_token(client):
    resp = client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR, "dpi": 150})
    assert resp.status_code == 401


def test_chart_render_returns_a_png(client, internal_auth_headers):
    resp = client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR, "dpi": 150}, headers=internal_auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content.startswith(PNG_MAGIC)


def test_chart_render_dpi_changes_the_pixel_size(client, internal_auth_headers):
    w150 = _png_width(client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR, "dpi": 150}, headers=internal_auth_headers).content)
    w600 = _png_width(client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR, "dpi": 600}, headers=internal_auth_headers).content)
    assert 3.8 <= w600 / w150 <= 4.2


def test_chart_render_default_dpi_is_150(client, internal_auth_headers):
    explicit = client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR, "dpi": 150}, headers=internal_auth_headers).content
    default = client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR}, headers=internal_auth_headers).content
    assert _png_width(explicit) == _png_width(default)


def test_chart_render_unknown_type_is_404(client, internal_auth_headers):
    resp = client.post("/internal/charts/render", json={"chartType": "nope", "body": BAR, "dpi": 150}, headers=internal_auth_headers)
    assert resp.status_code == 404


def test_chart_render_rejects_out_of_range_dpi(client, internal_auth_headers):
    for dpi in (0, 71, 601, -5):
        resp = client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR, "dpi": dpi}, headers=internal_auth_headers)
        assert resp.status_code == 422, dpi


def test_chart_render_rejects_unknown_fields(client, internal_auth_headers):
    resp = client.post("/internal/charts/render", json={"chartType": "bar", "body": BAR, "dpi": 150, "extra": 1}, headers=internal_auth_headers)
    assert resp.status_code == 422


def test_chart_render_bad_data_is_a_422_not_a_500(client, internal_auth_headers):
    resp = client.post("/internal/charts/render", json={"chartType": "bar", "body": {"data": "not-a-list"}, "dpi": 150}, headers=internal_auth_headers)
    assert resp.status_code == 422


# ---- slides ----------------------------------------------------------------------------

SLIDE = {"sceneGraph": {"layers": [{"id": "slide-1"}]}, "slideId": "slide-1", "dpi": 300}


def test_slide_render_requires_the_internal_token(client):
    assert client.post("/internal/slides/render", json=SLIDE).status_code == 401


def test_slide_render_returns_the_renderers_png_and_passes_dpi_through(client, internal_auth_headers, fake_renderer):
    resp = client.post("/internal/slides/render", json=SLIDE, headers=internal_auth_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content.startswith(PNG_MAGIC)
    call = fake_renderer.render_slides_calls[-1]
    assert call["slide_ids"] == ["slide-1"]
    assert call["dpi"] == 300
    assert call["img_format"] == "PNG"
    assert call["for_pdf"] is False


def test_slide_render_default_dpi_is_native_size(client, internal_auth_headers, fake_renderer):
    body = {"sceneGraph": {"layers": [{"id": "s"}]}, "slideId": "s"}
    client.post("/internal/slides/render", json=body, headers=internal_auth_headers)
    assert fake_renderer.render_slides_calls[-1]["dpi"] == 96


def test_slide_render_rejects_out_of_range_dpi_and_missing_fields(client, internal_auth_headers):
    for dpi in (0, -1, 601):
        resp = client.post("/internal/slides/render", json={**SLIDE, "dpi": dpi}, headers=internal_auth_headers)
        assert resp.status_code == 422, dpi
    no_slide = {"sceneGraph": {}, "dpi": 96}
    assert client.post("/internal/slides/render", json=no_slide, headers=internal_auth_headers).status_code == 422


def test_slide_render_with_nothing_rendered_is_422(client, internal_auth_headers, fake_renderer):
    from app.interfaces.renderer_port import RenderResult

    async def empty(**kwargs):
        return RenderResult(slides=[])

    fake_renderer.render_slides = empty
    resp = client.post("/internal/slides/render", json=SLIDE, headers=internal_auth_headers)
    assert resp.status_code == 422


# ---- measure ---------------------------------------------------------------------------

MEASURE = {"sceneGraph": {"layers": [{"id": "slide-1"}]}, "slideId": "slide-1"}


def test_slide_measure_requires_the_internal_token(client):
    assert client.post("/internal/slides/measure", json=MEASURE).status_code == 401


def test_slide_measure_returns_the_renderers_geometry(client, internal_auth_headers, fake_renderer):
    fake_renderer.measure_result = {"canvas": {"width": 960, "height": 672}, "nodes": [{"id": "t1", "rect": {"x": 1, "y": 2, "width": 3, "height": 4}}]}
    resp = client.post("/internal/slides/measure", json=MEASURE, headers=internal_auth_headers)
    assert resp.status_code == 200
    assert resp.json()["nodes"][0]["id"] == "t1"
    assert fake_renderer.measure_slide_calls[-1]["slide_id"] == "slide-1"


def test_slide_measure_rejects_bad_requests(client, internal_auth_headers):
    assert client.post("/internal/slides/measure", json={"sceneGraph": {}}, headers=internal_auth_headers).status_code == 422
    assert client.post("/internal/slides/measure", json={**MEASURE, "extra": 1}, headers=internal_auth_headers).status_code == 422


def test_slide_measure_that_cannot_be_measured_is_422(client, internal_auth_headers, fake_renderer):
    async def boom(**kwargs):
        raise ValueError("The slide could not be measured")

    fake_renderer.measure_slide = boom
    assert client.post("/internal/slides/measure", json=MEASURE, headers=internal_auth_headers).status_code == 422
