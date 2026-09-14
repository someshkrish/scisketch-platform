"""Internal-caller auth dependency.

Single shared verification path (app.services.security.service_identity) for every internal
route — each route declares the caller it expects via require_caller(expected); nothing here
re-implements the HMAC check. Mirrors the Java side's split: service_identity proves who signed
the token and that it hasn't expired, this module decides whether that's who a given route
expects.
"""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException

from app.config import Settings, get_settings
from app.services.security.service_identity import verify_token


def require_caller(expected_service: str):
    """Every caller into this service is Spring, so this always verifies against
    SPRING_SERVICE_SECRET — expected_service is still explicit per route (rather than hardcoded
    once) so a route's expected caller is self-documenting and the check stays meaningful if a
    second internal caller is ever introduced."""

    def _dependency(
        x_internal_service_token: str | None = Header(default=None),
        settings: Settings = Depends(get_settings),
    ) -> None:
        try:
            issuer = verify_token(x_internal_service_token, settings.SPRING_SERVICE_SECRET)
        except ValueError:
            raise HTTPException(status_code=401, detail="Unauthorized")
        if issuer != expected_service:
            raise HTTPException(status_code=401, detail="Unauthorized")

    return _dependency
