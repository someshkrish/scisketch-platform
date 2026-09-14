import io

from PIL import Image


def _make_png_bytes(width: int, height: int) -> bytes:
    img = Image.new("RGBA", (width, height), (255, 0, 0, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_process_success_writes_thumbnails_and_icons_same_bucket_as_source(
    client, internal_auth_headers, fake_storage, settings
):
    key = "original/protein_1.png"
    fake_storage.save(bucket=settings.S3_BUCKET, key=key, data=_make_png_bytes(200, 200), content_type="image/png")

    resp = client.post("/process", json={"key": key, "pdbId": "1ABC"}, headers=internal_auth_headers)

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["pdbId"] == "1ABC"
    assert body["thumb_md_key"] == "thumbnails/protein_1.png"
    assert body["thumb_sm_key"] == "icons/protein_1.png"
    # Same bucket as the source image (S3_BUCKET/"protein-assets"), never the download bucket —
    # a copy-paste refactor could silently invert this.
    assert (settings.S3_BUCKET, "thumbnails/protein_1.png") in fake_storage.objects
    assert (settings.S3_BUCKET, "icons/protein_1.png") in fake_storage.objects
    assert (settings.S3_BUCKET_DOWNLOAD, "thumbnails/protein_1.png") not in fake_storage.objects


def test_process_defaults_pdb_id_to_unknown(client, internal_auth_headers, fake_storage, settings):
    key = "original/no_pdb.png"
    fake_storage.save(bucket=settings.S3_BUCKET, key=key, data=_make_png_bytes(50, 50), content_type="image/png")

    resp = client.post("/process", json={"key": key}, headers=internal_auth_headers)

    assert resp.status_code == 200
    assert resp.json()["pdbId"] == "unknown"


def test_process_rejects_image_over_max_pixels(client, internal_auth_headers, fake_storage, settings, monkeypatch):
    from app.services.images import image_processing_service as svc

    # Real 64MP+ PNG bytes would be slow to construct in a test; simulate the boundary by
    # lowering the cap instead of the input size, exercising the same comparison branch.
    monkeypatch.setattr(svc, "MAX_IMAGE_PIXELS", 100)
    key = "original/big.png"
    fake_storage.save(bucket=settings.S3_BUCKET, key=key, data=_make_png_bytes(20, 20), content_type="image/png")

    resp = client.post("/process", json={"key": key}, headers=internal_auth_headers)

    assert resp.status_code == 413


def test_process_accepts_image_at_boundary(client, internal_auth_headers, fake_storage, settings, monkeypatch):
    from app.services.images import image_processing_service as svc

    monkeypatch.setattr(svc, "MAX_IMAGE_PIXELS", 400)  # exactly 20x20
    key = "original/boundary.png"
    fake_storage.save(bucket=settings.S3_BUCKET, key=key, data=_make_png_bytes(20, 20), content_type="image/png")

    resp = client.post("/process", json={"key": key}, headers=internal_auth_headers)

    assert resp.status_code == 200
