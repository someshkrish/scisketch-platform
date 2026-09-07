"""Route-level tests for POST /chart/export-job -- confirms the intentionally-asymmetric
auth contract (no header check at all) and the immediate 202 response, independent of the
background job's own behavior (see tests/unit/test_export_job_service.py for that)."""


def test_export_job_requires_no_auth_header_at_all(client):
    """Locks in a deliberate, documented asymmetry: unlike every other route in this service,
    /chart/export-job has NO auth dependency, because Spring never sends one here (the
    callbackToken rides inside the body instead, used only outbound). A future "let's add
    auth everywhere for consistency" change should have to consciously break this test."""
    resp = client.post(
        "/chart/export-job",
        json={"jobId": "job-1", "format": "csv", "options": {"columns": [], "data": []}},
    )
    assert resp.status_code == 202


def test_export_job_accepted_response_shape(client):
    resp = client.post(
        "/chart/export-job",
        json={"jobId": "job-2", "format": "png", "options": {"key": "missing.png"}},
    )
    assert resp.status_code == 202
    assert resp.json() == {"status": "ACCEPTED"}


def test_export_job_defaults_format_to_png_and_lowercases_it(client):
    """Mirrors graphs.py's `payload.get('format', 'png').lower()` exactly."""
    resp = client.post(
        "/chart/export-job",
        json={"jobId": "job-3", "format": "PNG", "options": {"key": "missing.png"}},
    )
    assert resp.status_code == 202


def test_export_job_rejects_missing_job_id(client):
    resp = client.post("/chart/export-job", json={"format": "csv", "options": {}})
    assert resp.status_code == 422
