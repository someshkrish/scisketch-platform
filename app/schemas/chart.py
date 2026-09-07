"""Open envelope for the 25 chart-rendering endpoints (all served via /chart/{type}/base64).

Spring's ChartController forwards `@RequestBody Map<String, Object> body` completely
opaquely — it never validates per-chart-type shape, and the 25 builder functions each read a
different, large set of keys (title, x_label, matrix, x_col/y_col/group_col, well-plate grid
dims, ...). Modeling all of those as 25 typed Pydantic schemas would be a large, separate
undertaking with zero wire-compat benefit (same reasoning the migration plan applies to NOT
splitting builders.py into 25 files in this pass) — so this stays one permissive envelope with
`extra="allow"` and only the couple of fields nearly every builder reads in common typed
explicitly. Unknown/per-type fields still flow through via `.model_extra` /
`model_dump(exclude_none=False)`, so Spring can never be broken by a field this model doesn't
know about.

No `format` field: that was only ever read by the plain (non-base64) `/chart/{type}` route,
which has been removed as dead code (see app/routers/charts.py) — the base64 route always
renders PNG regardless of what a caller sends, so a typed `format` field here would be inert.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class ChartRequestEnvelope(BaseModel):
    model_config = ConfigDict(extra="allow")

    title: str | None = None
    style: dict[str, Any] | None = None

    def to_builder_dict(self) -> dict[str, Any]:
        """Reconstructs the raw dict a builder function expects — every key the caller
        actually sent (typed or extra), and nothing else.

        `exclude_unset=True` is deliberate: builders call `req_data.get("title", "Bar Chart")`
        — if we always emitted `"title": None` for a caller who omitted it (as a naive
        `model_dump()` would, since `title` has a `None` default), `.get()` would return
        `None` instead of falling through to the builder's own default, since the KEY would
        exist. Only forwarding keys the caller actually set reproduces Flask's
        `request.get_json()` dict exactly — a key is either present (with whatever value was
        sent, including an explicit null) or absent.
        """
        return self.model_dump(exclude_unset=True)
