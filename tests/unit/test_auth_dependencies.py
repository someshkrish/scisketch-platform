"""Auth-dependency tests for require_caller / service_identity.

Covers /process here; /internal/exports, /internal/thumbnails and /chart/* are covered in
tests/integration, all via the same require_caller dependency and x-internal-service-token
header -- there is only one internal-caller identity to authenticate against now (Spring), not
three separate static tokens.
"""
from app.services.security.service_identity import issue_token


def test_internal_route_rejects_missing_header(client):
    resp = client.post("/process", json={"key": "original/x.png"})
    assert resp.status_code == 401


def test_internal_route_rejects_malformed_token(client):
    resp = client.post(
        "/process", json={"key": "original/x.png"}, headers={"x-internal-service-token": "wrong"}
    )
    assert resp.status_code == 401


def test_internal_route_rejects_token_signed_with_wrong_secret(client):
    forged = issue_token("not-the-real-secret", "scisketch-server")
    resp = client.post(
        "/process", json={"key": "original/x.png"}, headers={"x-internal-service-token": forged}
    )
    assert resp.status_code == 401


def test_internal_route_rejects_token_from_unexpected_issuer(client, settings):
    wrong_issuer = issue_token(settings.SPRING_SERVICE_SECRET, "some-other-service")
    resp = client.post(
        "/process", json={"key": "original/x.png"}, headers={"x-internal-service-token": wrong_issuer}
    )
    assert resp.status_code == 401


def test_internal_route_accepts_correct_token(client, internal_auth_headers, fake_storage):
    # Correct token still needs a real object to fetch; assert we get past auth (no 401),
    # not that the whole pipeline succeeds (that's covered in test_image_processing.py).
    resp = client.post(
        "/process", json={"key": "missing/x.png"}, headers=internal_auth_headers
    )
    assert resp.status_code != 401
