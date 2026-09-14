"""Locks in the fragile `/chart/{type}/base64` wire contract with Spring: the response's
`image` field must contain the literal substring `key=` immediately followed by the raw S3
key, because Spring's ChartController extracts it via a naive substring search rather than
real URL parsing (see app/schemas/chart_response.py's docstring).
"""
from __future__ import annotations


def test_chart_base64_response_contains_literal_key_equals_substring(client, internal_auth_headers, fake_storage, settings):
    payload = {"data": [{"label": "A", "value": 1}, {"label": "B", "value": 2}]}

    resp = client.post("/chart/bar/base64", json=payload, headers=internal_auth_headers)

    assert resp.status_code == 200
    body = resp.json()
    assert "key=" in body["image"]

    extracted_key = body["image"].split("key=", 1)[1]
    assert (settings.S3_BUCKET, extracted_key) in fake_storage.objects
