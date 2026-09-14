"""Shared HMAC-signed service-identity tokens.

The one place in this service that does HMAC work for internal service-to-service auth. Token
shape: ``base64url(json({"iss","iat","exp"})) + "." + base64url(HMAC-SHA256(secret, payload))``.
Not a JWT library -- the claim set is three fields and hmac/hashlib are already stdlib, so
pulling in a dependency isn't warranted. Mirrors
``com.scisketch.render.security.ServiceIdentityTokenService`` on the Spring side exactly (same
token shape, same field names) so the two are provably interoperable.

Deliberately does NOT take an "expected issuer" here: this module only proves who signed a token
and that it hasn't expired. Deciding whether that issuer is who a given route expects is the
caller's job (see ``app.dependencies.auth.require_caller``), keeping this reusable for every
internal route rather than baking in one route's expectations.
"""
from __future__ import annotations

import base64
import hmac
import json
import time
from hashlib import sha256

# Freshly minted per outbound call, so a captured token stops working within a minute.
_TTL_SECONDS = 60


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _sign(secret: str, data: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), data.encode("utf-8"), sha256).digest()
    return _b64url_encode(digest)


def issue_token(secret: str, issuer: str, ttl_seconds: int = _TTL_SECONDS) -> str:
    now = int(time.time())
    payload = {"iss": issuer, "iat": now, "exp": now + ttl_seconds}
    payload_b64 = _b64url_encode(json.dumps(payload).encode("utf-8"))
    return f"{payload_b64}.{_sign(secret, payload_b64)}"


def verify_token(token: str | None, secret: str) -> str:
    """Returns the verified issuer on success; raises ValueError on any failure."""
    if not token:
        raise ValueError("Missing service token")
    try:
        payload_b64, signature = token.split(".", 1)
    except ValueError as exc:
        raise ValueError("Malformed service token") from exc

    expected_signature = _sign(secret, payload_b64)
    if not hmac.compare_digest(expected_signature, signature):
        raise ValueError("Invalid service token signature")

    try:
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("Malformed service token payload") from exc

    issuer = payload.get("iss")
    if not isinstance(issuer, str) or not issuer:
        raise ValueError("Malformed service token payload")

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or time.time() > exp:
        raise ValueError("Service token expired")

    return issuer
