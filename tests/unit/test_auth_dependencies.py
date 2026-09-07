"""Auth-dependency tests, per the migration plan's explicit test list.

Covers /process (utils token) here; /internal/exports and /internal/thumbnails (export
token) are covered in tests/integration once those routers exist (Phase B).
"""


def test_utils_token_rejects_missing_header(client):
    resp = client.post("/process", json={"key": "original/x.png"})
    assert resp.status_code == 401


def test_utils_token_rejects_wrong_value(client):
    resp = client.post(
        "/process", json={"key": "original/x.png"}, headers={"x-internal-token": "wrong"}
    )
    assert resp.status_code == 401


def test_utils_token_accepts_correct_value(client, utils_auth_headers, fake_storage):
    # Correct token still needs a real object to fetch; assert we get past auth (no 401),
    # not that the whole pipeline succeeds (that's covered in test_image_processing.py).
    resp = client.post(
        "/process", json={"key": "missing/x.png"}, headers=utils_auth_headers
    )
    assert resp.status_code != 401
