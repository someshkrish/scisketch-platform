"""Port of node-microservice/src/services/callbackClient.js using httpx.AsyncClient.

Preserves the exact header (`x-internal-callback-token`), the exact payload merge
(`{status, ...details}`), and the non-throwing best-effort behavior — a callback failure is
logged and swallowed, never propagated, matching Node's try/catch around fetch(). Spring only
checks `is2xxSuccessful()` and never validates error-body shape, so there is nothing to match
on the failure path beyond "don't crash the caller."
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger("scisketch_platform.callbacks")


async def report_progress(
    callback_url: str | None,
    payload: dict[str, Any],
    *,
    token: str | None,
) -> None:
    """`payload` must already include `status` (and jobId/sketchId, result/error, etc.) — this
    function does not reshape it, it only attaches auth and posts it."""
    if not callback_url:
        return

    headers = {"Content-Type": "application/json"}
    if token:
        headers["x-internal-callback-token"] = token

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(callback_url, json=payload, headers=headers)
            if not response.is_success:
                logger.error("Callback to %s failed with status %s", callback_url, response.status_code)
    except httpx.HTTPError as exc:
        logger.error("Callback to %s errored: %s", callback_url, exc)
