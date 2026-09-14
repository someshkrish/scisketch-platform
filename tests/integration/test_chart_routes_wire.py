"""Route-level tests for the chart dispatch layer that don't depend on any specific chart
builder's math/rendering being correct — those are covered per-builder in
tests/unit/test_chart_builders_smoke.py. These lock in the dispatch/auth/routing contract.

Only /chart/{type}/base64 is exposed — the plain, non-base64 route was removed as confirmed
dead code (no caller in the client or in Spring's ChartController).
"""


def test_chart_routes_require_internal_service_token(client):
    resp = client.post("/chart/bar/base64", json={"data": []})
    assert resp.status_code == 401


def test_unknown_chart_type_is_404(client, internal_auth_headers):
    resp = client.post("/chart/not-a-real-chart-type/base64", json={}, headers=internal_auth_headers)
    assert resp.status_code == 404


def test_plain_chart_route_no_longer_exists(client, internal_auth_headers):
    resp = client.post("/chart/bar", json={"data": []}, headers=internal_auth_headers)
    assert resp.status_code == 404


def test_mixed_traces_base64_route_exists(client, internal_auth_headers):
    resp = client.post("/chart/mixed-traces/base64", json={"traces": []}, headers=internal_auth_headers)
    assert resp.status_code != 404
