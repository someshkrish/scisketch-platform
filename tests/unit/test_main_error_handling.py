"""Tests for the global unhandled-exception handler registered in app/main.py.

Every route in this service returns a JSON error body on failure (HTTPException -> {"detail":
...}); before this handler existed, a bug that raised anything else would fall through to
uvicorn/Starlette's bare default 500 instead -- the one response shape that didn't match the
rest of the service's error contract, and with no guaranteed server-side log of what happened.
"""
import json
from types import SimpleNamespace

from app.main import unhandled_exception_handler


def _fake_request(method: str = "GET", path: str = "/boom") -> SimpleNamespace:
    return SimpleNamespace(method=method, url=SimpleNamespace(path=path))


async def test_unhandled_exception_returns_generic_500_json():
    response = await unhandled_exception_handler(_fake_request(), ValueError("something broke"))

    assert response.status_code == 500
    assert json.loads(response.body) == {"detail": "Internal server error"}


async def test_unhandled_exception_response_never_leaks_the_exception_message():
    """The client-facing body must stay generic regardless of what the exception says --
    only the server-side log (asserted via caplog) gets the real detail."""
    response = await unhandled_exception_handler(
        _fake_request(), RuntimeError("leaked secret or internal path detail")
    )

    body = json.loads(response.body)
    assert "leaked secret" not in body["detail"]


async def test_unhandled_exception_is_logged_with_request_context(caplog):
    import logging

    with caplog.at_level(logging.ERROR, logger="scisketch_platform"):
        await unhandled_exception_handler(_fake_request(method="POST", path="/chart/export-job"), ValueError("boom"))

    assert any("POST" in r.message and "/chart/export-job" in r.message for r in caplog.records)
