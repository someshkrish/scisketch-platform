"""Internal-token auth dependencies.

Three separate secrets gate three separate trust boundaries — never alias one to another,
even though today they're all checked the same way (constant-time compare). This standardizes
Node's non-constant-time `!==` check onto the same `hmac.compare_digest` pattern Flask already
used, closing a small timing-attack gap during the merge.

`/chart/export-job` intentionally has NO auth dependency attached anywhere — Spring sends no
header on that route today (the callback token instead rides inside the body, used outbound
only). That asymmetry is a pre-existing gap, preserved here for wire-compat, not something
this migration silently "fixes" (see migration plan's Open Decisions).
"""
from __future__ import annotations

import hmac

from fastapi import Depends, Header, HTTPException

from app.config import Settings, get_settings


def require_export_token(
    x_internal_export_token: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    if not x_internal_export_token or not hmac.compare_digest(
        x_internal_export_token, settings.EXPORT_NODE_INTERNAL_TOKEN
    ):
        raise HTTPException(status_code=401, detail="Unauthorized")


def require_utils_token(
    x_internal_token: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    if not x_internal_token or not hmac.compare_digest(x_internal_token, settings.SCISKETCH_UTILS_TOKEN):
        raise HTTPException(status_code=401, detail="Unauthorized")
