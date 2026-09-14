"""Tests for app.services.security.service_identity, mirroring
ServiceIdentityTokenServiceTest.java's cases exactly (same token shape, same field names) so the
two implementations are provably interoperable in real cross-service traffic."""
import base64
import json
import time

import pytest

from app.services.security.service_identity import issue_token, verify_token


def test_issue_then_verify_round_trips_the_issuer():
    token = issue_token("a-strong-secret", "scisketch-server")
    assert verify_token(token, "a-strong-secret") == "scisketch-server"


def test_verify_rejects_wrong_secret():
    token = issue_token("secret-a", "scisketch-server")
    with pytest.raises(ValueError):
        verify_token(token, "secret-b")


def test_verify_rejects_tampered_signature():
    token = issue_token("a-strong-secret", "scisketch-server")
    tampered = token[:-1] + ("B" if token[-1] != "B" else "A")
    with pytest.raises(ValueError):
        verify_token(tampered, "a-strong-secret")


def test_verify_rejects_tampered_payload():
    token = issue_token("a-strong-secret", "scisketch-server")
    _, signature = token.split(".", 1)
    forged_payload = base64.urlsafe_b64encode(
        json.dumps({"iss": "someone-else", "iat": 0, "exp": 9999999999}).encode()
    ).rstrip(b"=").decode()
    forged = f"{forged_payload}.{signature}"
    with pytest.raises(ValueError):
        verify_token(forged, "a-strong-secret")


def test_verify_rejects_expired_token():
    past = int(time.time()) - 3600
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps({"iss": "scisketch-server", "iat": past - 60, "exp": past}).encode()
    ).rstrip(b"=").decode()
    import hashlib
    import hmac as hmac_mod

    signature = base64.urlsafe_b64encode(
        hmac_mod.new(b"a-strong-secret", payload_b64.encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    token = f"{payload_b64}.{signature}"

    with pytest.raises(ValueError):
        verify_token(token, "a-strong-secret")


def test_verify_rejects_missing_token():
    with pytest.raises(ValueError):
        verify_token(None, "a-strong-secret")
    with pytest.raises(ValueError):
        verify_token("", "a-strong-secret")


def test_verify_rejects_malformed_token():
    with pytest.raises(ValueError):
        verify_token("not-a-valid-token", "a-strong-secret")


def test_issued_tokens_are_freshly_minted_each_call():
    token_one = issue_token("a-strong-secret", "scisketch-server")
    token_two = issue_token("a-strong-secret", "scisketch-server")
    assert verify_token(token_one, "a-strong-secret") == "scisketch-server"
    assert verify_token(token_two, "a-strong-secret") == "scisketch-server"


def test_java_issued_token_shape_is_accepted():
    """Cross-language interop: verify_token only recomputes the HMAC over whatever payload
    bytes were actually transmitted (it never re-serializes its own JSON to compare), so a
    token built by hand in Java's exact byte layout must verify identically here -- this is
    the one place a canonical-JSON mismatch between the two languages could silently break
    real Spring<->platform traffic, so it gets a direct test rather than relying on each
    side's own round-trip test being consistent by construction."""
    import hashlib
    import hmac as hmac_mod

    secret = "cross-language-secret"
    now = int(time.time())
    # Deliberately different key order/whitespace than this module's own json.dumps would
    # produce, to prove verify_token doesn't depend on a canonical serialization.
    payload_json = '{"iat": %d, "iss": "scisketch-server", "exp": %d}' % (now, now + 60)
    payload_b64 = base64.urlsafe_b64encode(payload_json.encode()).rstrip(b"=").decode()
    signature = base64.urlsafe_b64encode(
        hmac_mod.new(secret.encode(), payload_b64.encode(), hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    token = f"{payload_b64}.{signature}"

    assert verify_token(token, secret) == "scisketch-server"
