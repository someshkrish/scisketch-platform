def _valid_thumbnail_body(**overrides):
    body = {
        "sketchId": "sketch-1",
        "userId": "user-1",
        "sceneGraph": {"slides": [{"id": "slide-1"}]},
        "callbackUrl": "http://spring/internal/callbacks/thumbnail",
    }
    body.update(overrides)
    return body


def test_thumbnails_requires_export_token(client):
    resp = client.post("/internal/thumbnails", json=_valid_thumbnail_body())
    assert resp.status_code == 401


def test_thumbnails_accepted_immediately(client, internal_auth_headers, fake_renderer, fake_storage, settings):
    resp = client.post("/internal/thumbnails", json=_valid_thumbnail_body(), headers=internal_auth_headers)

    assert resp.status_code == 202
    assert resp.json() == {"accepted": True, "sketchId": "sketch-1"}
    assert len(fake_renderer.capture_thumbnail_calls) == 1
    assert (settings.S3_BUCKET, "sketches/user-1/sketch-1/thumbnail.png") in fake_storage.objects


def test_thumbnails_rejects_missing_required_field(client, internal_auth_headers):
    body = _valid_thumbnail_body()
    del body["userId"]
    resp = client.post("/internal/thumbnails", json=body, headers=internal_auth_headers)
    assert resp.status_code == 422
