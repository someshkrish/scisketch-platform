from app.schemas.enums import ExportFormat
from app.services.export import export_service


def _valid_export_body(**overrides):
    body = {
        "jobId": "job-1",
        "sketchId": "sketch-1",
        "sceneGraph": {"slides": [{"id": "slide-1"}]},
        "format": "pdf",
        "slideIds": ["slide-1"],
    }
    body.update(overrides)
    return body


def test_exports_requires_export_token(client):
    resp = client.post("/internal/exports", json=_valid_export_body())
    assert resp.status_code == 401


def test_export_token_rejects_wrong_value(client):
    resp = client.post(
        "/internal/exports",
        json=_valid_export_body(),
        headers={"x-internal-export-token": "wrong"},
    )
    assert resp.status_code == 401


def test_export_token_and_utils_token_are_independent(client, utils_auth_headers):
    """A correct x-internal-token (utils) must NOT satisfy the export-token dependency —
    the three internal secrets must never be accidentally interchangeable."""
    resp = client.post("/internal/exports", json=_valid_export_body(), headers=utils_auth_headers)
    assert resp.status_code == 401


def test_exports_accepted_immediately_with_jobid(client, export_auth_headers, monkeypatch, fake_renderer):
    class FakeExporter:
        async def assemble(self, result, ctx):
            from app.interfaces.exporter_port import ExportedFile

            return ExportedFile(buffer=b"PDF", content_type="application/pdf", extension="pdf")

    monkeypatch.setitem(export_service.EXPORTERS, ExportFormat.PDF, FakeExporter())

    resp = client.post("/internal/exports", json=_valid_export_body(), headers=export_auth_headers)

    assert resp.status_code == 202
    assert resp.json() == {"accepted": True, "jobId": "job-1"}
    # BackgroundTasks runs synchronously under TestClient before the response context closes.
    assert len(fake_renderer.render_slides_calls) == 1


def test_exports_rejects_invalid_format(client, export_auth_headers):
    resp = client.post(
        "/internal/exports", json=_valid_export_body(format="not-a-format"), headers=export_auth_headers
    )
    assert resp.status_code == 422
