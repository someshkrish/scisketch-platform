from app.schemas.enums import ExportFormat
from app.services.export import export_service
from app.services.security.service_identity import issue_token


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


def test_exports_requires_internal_service_token(client):
    resp = client.post("/internal/exports", json=_valid_export_body())
    assert resp.status_code == 401


def test_exports_rejects_malformed_token(client):
    resp = client.post(
        "/internal/exports",
        json=_valid_export_body(),
        headers={"x-internal-service-token": "wrong"},
    )
    assert resp.status_code == 401


def test_exports_rejects_token_signed_with_platform_secret(client, settings):
    """A token signed with this service's OWN outbound secret (as if scisketch-platform were
    calling itself, claiming to be scisketch-server) must not authenticate this route -- the
    two service secrets must never be accidentally interchangeable."""
    token = issue_token(settings.PLATFORM_SERVICE_SECRET, "scisketch-server")
    resp = client.post(
        "/internal/exports", json=_valid_export_body(), headers={"x-internal-service-token": token}
    )
    assert resp.status_code == 401


def test_exports_accepted_immediately_with_jobid(client, internal_auth_headers, monkeypatch, fake_renderer):
    class FakeExporter:
        async def assemble(self, result, ctx):
            from app.interfaces.exporter_port import ExportedFile

            return ExportedFile(buffer=b"PDF", content_type="application/pdf", extension="pdf")

    monkeypatch.setitem(export_service.EXPORTERS, ExportFormat.PDF, FakeExporter())

    resp = client.post("/internal/exports", json=_valid_export_body(), headers=internal_auth_headers)

    assert resp.status_code == 202
    assert resp.json() == {"accepted": True, "jobId": "job-1"}
    # BackgroundTasks runs synchronously under TestClient before the response context closes.
    assert len(fake_renderer.render_slides_calls) == 1


def test_exports_rejects_invalid_format(client, internal_auth_headers):
    resp = client.post(
        "/internal/exports", json=_valid_export_body(format="not-a-format"), headers=internal_auth_headers
    )
    assert resp.status_code == 422
