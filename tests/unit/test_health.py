def test_health_is_public(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_root_is_public(client):
    resp = client.get("/")
    assert resp.status_code == 200
