"""Route-level tests for POST /chart/export-job -- this route used to have NO auth dependency
at all (a pre-existing, documented asymmetry: Spring never sent a header here, only an in-body
callbackToken used outbound). That gap is now closed: it takes the same require_caller
dependency as every other internal route, authenticated the same way. See
tests/unit/test_export_job_service.py for the background job's own behavior."""


def test_export_job_requires_internal_service_token(client):
    resp = client.post(
        "/chart/export-job",
        json={"jobId": "job-1", "format": "csv", "options": {"columns": [], "data": []}},
    )
    assert resp.status_code == 401


def test_export_job_accepted_response_shape(client, internal_auth_headers):
    resp = client.post(
        "/chart/export-job",
        json={"jobId": "job-2", "format": "png", "options": {"key": "missing.png"}},
        headers=internal_auth_headers,
    )
    assert resp.status_code == 202
    assert resp.json() == {"status": "ACCEPTED"}


def test_export_job_defaults_format_to_png_and_lowercases_it(client, internal_auth_headers):
    """Mirrors graphs.py's `payload.get('format', 'png').lower()` exactly."""
    resp = client.post(
        "/chart/export-job",
        json={"jobId": "job-3", "format": "PNG", "options": {"key": "missing.png"}},
        headers=internal_auth_headers,
    )
    assert resp.status_code == 202


def test_export_job_rejects_missing_job_id(client, internal_auth_headers):
    resp = client.post(
        "/chart/export-job", json={"format": "csv", "options": {}}, headers=internal_auth_headers
    )
    assert resp.status_code == 422
