"""POST /internal/pdf/text: auth, the raw-body contract, and the refusals."""
from tests.unit.test_pdf_text import make_pdf


def test_requires_the_internal_token(client):
    assert client.post("/internal/pdf/text", content=make_pdf(["x"]), headers={"content-type": "application/pdf"}).status_code == 401


def test_returns_pages_text_and_title(client, internal_auth_headers):
    resp = client.post("/internal/pdf/text", content=make_pdf(["Western blot of LC3"], title="Methods"),
                       headers={**internal_auth_headers, "content-type": "application/pdf"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["pages"] == 1 and "Western blot of LC3" in body["text"] and body["title"] == "Methods" and body["truncated"] is False


def test_a_non_pdf_is_a_422(client, internal_auth_headers):
    resp = client.post("/internal/pdf/text", content=b"hello", headers={**internal_auth_headers, "content-type": "application/pdf"})
    assert resp.status_code == 422


def test_an_oversized_body_is_a_413(client, internal_auth_headers, monkeypatch):
    monkeypatch.setattr("app.routers.documents.MAX_PDF_BYTES", 10)
    resp = client.post("/internal/pdf/text", content=make_pdf(["x"]), headers={**internal_auth_headers, "content-type": "application/pdf"})
    assert resp.status_code == 413
