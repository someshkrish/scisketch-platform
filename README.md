# scisketch-platform

A Python/FastAPI service migrating **scisketch-utils** (Flask — chart rendering,
protein-image processing) and **node-microservice** (Express/Playwright — sketch/poster
export rendering, thumbnails) into one service. Spring Boot (`scisketch-server`) is not
modified by this migration; every endpoint here preserves the exact request/response wire
contract those two services already have with it.

`scisketch-utils`'s `/analytics/regression` endpoint was intentionally **not** ported —
analytics is not needed going forward, so that surface (schema, math, router, tests) was
dropped rather than migrated. `/analytics/*` does not exist on this service.

See the workspace-root `CLAUDE.md` / `DOCUMENTATION.md` for the overall system architecture.

## Status

Migration complete for both services' remaining endpoints, each phase additive and
independently revertible until cutover:

| Area | Status |
|---|---|
| App skeleton, auth, config, storage backends (local/S3) | Done |
| `/process` (protein image processing) | Done |
| 25 `/chart/*/base64` chart-rendering endpoints | Done |
| `/chart/export-job` | Done |
| `/internal/exports`, `/internal/thumbnails` (Playwright rendering + PDF/PPTX/image export, SSRF-guarded on all three rendering paths) | Done |
| `POST /internal/slides/render`, `POST /internal/charts/render` (synchronous one-image renders for the import feature, return `image/png`; see below) | Done (new, not part of the original migration) |

`scisketch-server` still points at the original `scisketch-utils`/`node-microservice`
containers in the main dev compose file — nothing routes to this service by default. See
"Local development" below for the separate compose file used to try the cutover.

## Synchronous render endpoints (import feature)

Added for `scisketch-server`'s image import (`docs/graph-image-wiring/IMPLEMENTATION.md`). Internal-only (same signed-token caller check as every other route), they answer with raw PNG bytes so Spring stores the file itself under the importing user.

| Endpoint | Body | Notes |
|---|---|---|
| `POST /internal/pdf/text` | the raw PDF as the request body (`Content-Type: application/pdf`, at most 30 MB) | Plain text for Spring's notes feature (`app/services/documents/pdf_text.py`, pypdf; nothing is executed or fetched). Returns `{pages, text, truncated, title}`; text is capped at 200,000 characters and 300 pages (`truncated` says more existed). 413 too large, 422 not a PDF / damaged / password-protected. A PDF with no text (a scan) returns an empty `text`. |
| `POST /internal/slides/render` | `{sceneGraph, slideId, dpi}` (`0 < dpi <= 600`, default 96 = the slide's native pixel size, fractional values allowed) | Same pipeline as "Export PNG": `RendererPort.render_slides` then `ImageExporter` (tiles very large canvases and stitches them), so the output equals exporting that slide at that dpi. 422 when nothing rendered. |
| `POST /internal/charts/render` | `{chartType, body, dpi}` (`72 <= dpi <= 600`, default 150) | `body` is exactly what `/chart/{type}/base64` takes. The chart is **re-drawn from the data** at that dpi (not resized): `app/services/charts/style.py` reads the dpi from the `render_dpi` ContextVar in `save_fig_to_bytes` (every builder ends there; the seaborn clustermap saves through its own `savefig` and reads the same value), so no builder changed. Default 150 keeps every existing caller identical. 404 unknown chart type, 422 builder failure. |

The service does not hot-reload: restart its container after changing `app/`.

## Architecture

- **Routers** (`app/routers/`) are thin — parse the request, call one service function, return
  the response. All business logic lives in `app/services/`, which never imports FastAPI.
- **Ports & Adapters**: `StorageBackend` (`app/interfaces/storage_backend.py`, implementations
  in `app/services/storage/`) and `RendererPort` (`app/interfaces/renderer_port.py`,
  implementation `PlaywrightRenderer`) isolate callers from S3/boto3 and Playwright
  specifically. Both are injected via FastAPI `Depends` (`app/dependencies/`), so tests swap
  in fakes via `dependency_overrides` instead of mocking boto3/Playwright internals.
- **Strategy + Registry**: `app/services/charts/registry.py` (chart type → builder function)
  and `app/services/export/registry.py` (export format → `Exporter`) — adding a new chart
  type or export format means adding one registry entry, not touching a router.
- **Pydantic models everywhere**: every request/response crossing an HTTP boundary is a typed
  `BaseModel`. Closed models (`extra="forbid"`) where this service and Spring both fully
  define the shape; open models (`extra="allow"` + explicit fields for known keys) where
  Spring forwards arbitrary per-chart-type bodies it never itself validates.

## Chart look defaults

How a chart looks when the request names no style (`style` in the `/chart/{type}/base64` body; see `app/services/charts/style.py` and `app/services/fonts/fonts_setup.py`):

- **Font.** Arimo, the open-source font with Arial's exact metrics (journals such as Nature, Science and Cell ask for Arial/Helvetica in figures; GraphPad Prism defaults to Arial). The bundled TTFs in `app/services/fonts/assets/` are **registered at startup** (`setup_fonts()` in `app/main.py`; before this nothing registered them, so the editor's Roboto / Helvetica choices silently drew in DejaVu Sans) and `font.family` is set to Arimo for any text a builder gives no family. A named font (`style.font_family`: `Roboto`, `Helvetica`, `Source Code Pro`, `DejaVu Sans`, `serif`, `monospace`, ...) goes through `resolve_font_family`, which always appends glyph fallbacks (Liberation Sans if installed, then DejaVu Sans) because the bundled files are Latin-only subsets with no Greek letters or `>=` / `<=`: a title like "Pearson Δctrl, α ≥ 2 µM" draws correctly instead of with empty boxes. Only installed fonts are listed (asking matplotlib for a missing one logs a warning on every chart).
- **Bar colour.** A one-series bar/column/barh chart draws every bar in one colour unless `style.colors` has two or more entries (an item's own `color` still wins). Grouped charts keep one colour per series.
- **Bar value labels** show three significant figures (`format_value_label`: 0.15, 12.3, 312) at the tick font size minus one.
- **Palettes grow with the chart** (`resolve_palette(style, n)` / `expand_palette` in `style.py`). A theme is a handful of colours (the editor's have five), so a chart with more series, bars or slices used to repeat colours and show identical legend swatches. Builders whose colour count grows with the data (grouped and per-bar bar charts, barh, line, scatter / mean-point, pie, mixed traces) now ask for exactly n colours: a categorical theme keeps its own first n colours, and when n is larger the colours are interpolated through the theme in OKLab (a perceptual space, so the steps look even; the theme's end colours are kept). A theme that is a steady light-to-dark ramp of one hue (the editor's `mono_*` themes, detected by lightness) is spread evenly over the ramp for any n, and a one-colour theme gives shades of it. Called without `n` the list comes back unchanged. Other builders still cycle `palette[i % len]`.
- **Crowded tick labels** (`fit_tick_labels` in `style.py`, run by `save_fig_to_bytes`, so every builder gets it). On category axes (labels set with `set_xticks` / `set_yticks`) it measures the labels as drawn: x labels that fit stay as they are; else long names with spaces wrap onto up to three lines; else they turn **45 degrees diagonal** (the original one-line text, hung from the tick); else upright; last resort the type shrinks (never below 6 pt). Crowded y labels (many rows) shrink instead, because rotating cannot help a horizontal label. Number axes and labels a builder already rotated are untouched. Wrapping must go through `set_xticklabels` (the axis formatter), since matplotlib re-applies the formatter's text on every draw and text set on a label object is lost at save time.
- **Horizontal bars (`barh`).** The request shape matches the vertical bar chart (`x_label` = the category column's title, `y_label` = the value column's), so the builder puts them on the opposite axes; the first data row is drawn at the top.

Tests: `tests/unit/test_chart_fonts.py`, `tests/unit/test_barh_chart.py`, `tests/unit/test_tick_labels.py`, `tests/unit/test_palette_expansion.py`.

## Deploying a slice (for example export-only on Zoho Catalyst AppSail)

The same image can run as the whole platform or as a slice of it. `ENABLED_ROUTERS` is `all` by default, or a comma-separated list of
`exports`, `thumbnails`, `renditions`, `proteins`, `documents`, `charts`, `chart_export_job`, `image_processing` (`/health` is always on; an unknown name
stops startup with the list of valid ones). Routers that are not enabled are never imported, so an `exports`-only host does not load
matplotlib, SciPy or pandas (import time about 0.5 s instead of 3 s), and their routes answer 404.

Export-only host (slide / poster to PNG, PDF, PPTX), settings that matter:

| Variable | Value | Why |
| :--- | :--- | :--- |
| `ENABLED_ROUTERS` | `exports` | only `POST /internal/exports` |
| `BROWSER_PRELOAD` | `false` | AppSail kills an instance that is not listening within 10 s; Chromium then starts on the first export |
| `MAX_CONCURRENT_BROWSER_TASKS` | `1` | one 2 GB instance renders one export at a time |
| `PORT` | the port configured on the host | the image listens on `$PORT` (default 8100) |
| `SPRING_SERVICE_SECRET`, `PLATFORM_SERVICE_SECRET`, `SPRING_APPLICATION_URL`, `S3_*`, `EXPORT_OUTPUT_MODE=s3`, `FRONTEND_EXPORT_RENDERER_URL` | same as the full platform | the signed hop to and from `scisketch-server`, R2, and the editor's export page |

On the Spring side the exports call uses `export.microservice.url` (`EXPORT_MICROSERVICE_URL`) while synchronous renders, measures, protein renders,
PDF text and thumbnails use `platform.url` (`PLATFORM_URL`), which falls back to `export.microservice.url` when unset. Point
`EXPORT_MICROSERVICE_URL` at the export host and `PLATFORM_URL` at the full platform. Graph and dataset exports (`/chart/export-job`) keep using
`SCISKETCH_UTILS_URL`.

## Local development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
playwright install chromium   # only needed for the export/thumbnail rendering endpoints
cp .env.example .env          # only for standalone runs outside docker-compose
uvicorn app.main:app --reload --port 8100
```

Or via the workspace root's **`docker-compose.platform.yml`** — a separate, standalone dev
compose file dedicated to trying this service out in place of `scisketch-utils` +
`scisketch-node-microservice`, with `scisketch-server`'s `SCISKETCH_UTILS_URL` /
`EXPORT_MICROSERVICE_URL` already pointed at it. The original `docker-compose.yml` is left
completely untouched — it keeps running the old two-service stack unmodified:

```bash
docker compose -f docker-compose.platform.yml up -d --build
```

## Running the tests

```bash
source .venv/bin/activate
python -m pytest -q
```

Layout mirrors the router split: `tests/unit/` (pure logic — schemas, services, storage key
conventions, chart rendering, SSRF guard) and `tests/integration/` (full route → faked
renderer/storage → response, via FastAPI `dependency_overrides`). Tests assert on wire-level
facts (response JSON, S3 object state, header values, PDF/PPTX/PNG structure), not on
internal call structure, so they stay valid regardless of internal refactors.

## Test coverage

139 tests, all passing. What follows is every area with explicit test coverage, split into
the **positive** (valid input / happy path) and **negative** (rejected input / error path /
security boundary) cases each area's tests actually assert on.

### Health (`tests/unit/test_health.py`)

- **Positive:** `/health` and `/` respond `200` with no auth header at all.

### Internal service-identity auth (`tests/unit/test_service_identity.py`, `tests/unit/test_auth_dependencies.py`, `tests/integration/test_exports_route.py`)

Every internal route is gated by one `require_caller(expected)` dependency, which verifies a signed, short-lived HMAC token (`x-internal-service-token`) via `app/services/security/service_identity.py` — not a static shared string. See `DOCUMENTATION.md` §7 for the token shape and the Java-side mirror (`ServiceIdentityTokenService`).

- **Positive:** `issue_token`/`verify_token` round-trip the signed issuer; a correctly-signed, correct-issuer token gets past `require_caller` (proven by absence of a `401`, not a full pipeline success); a token built with a different field order/whitespace than this module's own serializer still verifies (cross-language interop — the signature covers whatever bytes were actually transmitted, not a re-serialized canonical form).
- **Negative:** missing token → `401`; malformed token → `401`; wrong secret → `401`; tampered signature → `401`; tampered payload → `401`; expired token → `401`; a token signed with the **wrong service's own secret** (e.g. `PLATFORM_SERVICE_SECRET` presented as if Spring signed it) → `401` (proves the two secrets can never be accidentally aliased to each other).

### Image processing — `/process` (`tests/unit/test_image_processing.py`)

- **Positive:** a valid image is cropped, two thumbnails (`thumbnails/…`, `icons/…`) are generated and land in the **same** bucket as the source (`S3_BUCKET`, never the download bucket); an omitted `pdbId` defaults to `"unknown"`; an image exactly at the pixel-count boundary is accepted.
- **Negative:** an image over the decompression-bomb pixel cap is rejected with `413`.

### Chart rendering — `/chart/{type}/base64` (`tests/unit/test_chart_builders_smoke.py`, `tests/integration/test_chart_base64_contract.py`, `tests/integration/test_chart_routes_wire.py`)

- **Positive:** all 25 registered chart builders (bar, line, barh, pie, scatter, heatmap, well_plate, box, violin, mixed-traces, histogram, bubble, radar, volcano, swarm, survival, ternary, doseresponse, enzymekinetics, clusteredheatmap, pcabiplot, circos, sequencelogo, violinjitter, dendrogram), each given a payload shaped to the specific branch it reads, produce a real, non-corrupt PNG (magic-byte check + `PIL.Image.verify()`); the registry itself is checked to guarantee no chart type is silently missing a smoke-test payload; the base64 response's `"image"` field is verified to contain the literal `"key="` substring immediately followed by the *exact*, non-URL-decoded S3 key that was actually uploaded — this is the single most fragile wire contract with Spring, which extracts the key via a naive substring search, not real URL parsing; `mixed-traces/base64` is confirmed reachable.
- **Negative:** no auth header → `401`; an unregistered chart type → `404`; the plain (non-base64) `/chart/{type}` route is confirmed **gone** (`404`) — it was removed as dead code.

### Chart export job — `/chart/export-job` (`tests/unit/test_export_job_service.py`, `tests/integration/test_chart_export_job_route.py`)

- **Positive:** CSV export writes the right columns/rows to the caller-supplied bucket and reports `COMPLETED`; PNG export rescales an image by the requested DPI; a `?key=`-prefixed, URL-encoded source key (the exact shape a base64 chart response produces) is correctly unwrapped and decoded; JPEG export flattens a transparent source to a white background (JPEG has no alpha channel); `colorSpace: "Grayscale"` converts the output to single-channel; the route responds `202 {"status": "ACCEPTED"}` immediately; `format` is defaulted to `"png"` and lower-cased exactly like the original; the outbound completion/failure callback signs itself via `settings.PLATFORM_SERVICE_SECRET` like every other export/thumbnail path — this route used to have no inbound auth and relied on a caller-supplied body token instead, a pre-existing asymmetry that's now closed (see `DOCUMENTATION.md` §7).
- **Negative:** this route now requires the same `require_caller` auth as every other internal route (no auth header → `401`) — the pre-existing no-auth gap is closed; a missing `key` for a PNG/JPEG job reports `FAILED` with an explanatory error, not an unhandled exception; a source key that doesn't exist in storage reports `FAILED` rather than crashing the background task; an unsupported format string reports `FAILED`; a missing `jobId` in the request body → `422`.

### Callback payload enforcement (`tests/unit/test_callback_schema_enforcement.py`)

Spring's own validation of these payloads is inconsistent by field and by handler (confirmed
by reading `InternalCallbackController.java` directly: a missing `s3Key` on a `COMPLETED`
export callback is silently skipped — the job still gets marked `COMPLETED` and no error is
surfaced — while a missing `thumbnailKey` on a `COMPLETED` thumbnail callback is rejected with
`400`, a different behavior in the same controller class). Since Spring can't be relied on to
catch an incomplete payload, `ExportCallbackPayload`/`ThumbnailCallbackPayload` carry a
`model_validator` that makes it impossible to construct an inconsistent one on this side.

- **Positive:** a `RUNNING` export payload needs neither `result` nor `error`; a `COMPLETED` export payload with a `result` is accepted; a `FAILED` export/thumbnail payload with an `error` is accepted; a `COMPLETED` thumbnail payload with `thumbnailKey`/`sizeBytes`/`contentType` all present is accepted.
- **Negative:** a `COMPLETED` export payload with `result=None` raises `ValidationError` before any HTTP call is made; a `FAILED` export/thumbnail payload with no `error` raises; a `COMPLETED` thumbnail payload missing any of `thumbnailKey`/`sizeBytes`/`contentType` individually raises, naming the missing field.

### Export orchestration — `/internal/exports` (`tests/unit/test_export_service.py`, `tests/integration/test_exports_route.py`)

- **Positive:** a successful PDF export reports callbacks in the exact sequence `RUNNING` → `COMPLETED`, with a `result` containing the right filename/content-type; a PPTX-format request dispatches to the PPTX rendering path (`render_pptx_slides`), not the PNG/PDF path; the route responds `202 {"accepted": true, "jobId": ...}` immediately and the renderer is confirmed to have actually run.
- **Negative:** missing/malformed `x-internal-service-token` → `401`; a token signed with `PLATFORM_SERVICE_SECRET` (the wrong secret for this direction) → `401`; an invalid `format` value → `422`; an exporter that raises is caught and reported as a `FAILED` callback with the exception message, never left to crash the background task.

### Thumbnail orchestration — `/internal/thumbnails` (`tests/unit/test_thumbnail_service.py`, `tests/integration/test_thumbnails_route.py`)

- **Positive:** slide-id resolution picks the first `layers[]` entry for a poster sketch, the first `slides[]` entry for a slide sketch, and falls back to `"poster-root"` when neither is present; a completed thumbnail job saves to `sketches/{userId}/{sketchId}/thumbnail.png` in the protein-assets bucket and reports `COMPLETED` with the right key/size/content-type; an explicit `customKey` overrides that default path; the route responds `202` immediately and the saved object is confirmed present in storage.
- **Negative:** missing `x-internal-service-token` → `401`; a missing required field (`userId`) → `422`; a renderer failure is caught and reported as a `FAILED` callback rather than propagating.

### Playwright rendering pipeline (`tests/unit/test_playwright_renderer.py`)

All against a fully mocked Playwright `Page`/`Context`/`Browser` chain — no real browser involved.

- **Positive:** the non-tiled capture branch returns one `RenderedSlide` with real image data; the tiled branch returns all tiles with correctly scaled `physical_x/y` and slide-level `physical_width/height`; the "reload the page every 50 tiles" memory-flush workaround fires exactly `floor(N/50)` times for a 101-tile slide, never on the final tile; a PDF-format request always forces PNG capture (never JPEG) regardless of `pdf_quality`, since JPEG has no alpha channel; PPTX rendering correctly dispatches to `capturePptxSlide`; thumbnail capture returns the decoded PNG bytes; the SSRF guard (`context.route("**/*", …)`) is confirmed installed on **all three** rendering paths, including thumbnail capture (a gap the original Node service had and this service deliberately closes).
- **Negative:** implicitly covered by the mocked-page fixtures raising if an unexpected call shape is made; the tiling/timeout/format-forcing assertions above are the tests that would catch a regression here, since there is no separate "reject bad input" surface at this layer (validation happens earlier, at the route/schema boundary).

### PDF export (`tests/unit/test_pdf_exporter.py`)

- **Positive:** a single non-tiled slide produces exactly one PDF page sized to `logical_px × 72/96` points, with exactly one embedded image; a two-tile slide embeds exactly two positioned image XObjects on one page; enabling the watermark produces a strictly larger page content stream than the same export without it (proof something was actually drawn).

### PPTX export (`tests/unit/test_pptx_exporter.py`)

- **Positive:** the produced zip's entry list matches the OOXML package layout byte-for-byte (`[Content_Types].xml`, `_rels/.rels`, presentation/theme/master/layout parts plus one `slideN.xml` + `.rels` per slide); slide XML content and media files are written verbatim with correct relationship IDs (`rId1` → slide layout, subsequent IDs → each media file, `../media/...` targets matching the actual zip entries).

### Image (PNG/ZIP) export (`tests/unit/test_image_exporter_tiling.py`)

- **Positive:** two semi-transparent tiles stitch onto an opaque canvas via real alpha-compositing (specifically constructed so a naive `paste()` without a mask — the Sharp-vs-Pillow gotcha flagged during the port — would produce a visibly wrong, un-blended result and fail the test); a single-tile slide passes through byte-identical to the tile's own raw PNG, with no unnecessary re-encoding.

### Watermarking (`tests/unit/test_watermark.py`)

- **Positive:** applying the raster watermark changes pixel data while preserving image dimensions; JPEG inputs stay JPEG after watermarking; drawing the PDF watermark measurably increases the page's content stream size; the PDF (reportlab) and raster (Pillow) watermark implementations are verified — empirically, not by inspection — to rotate in the **same visual direction** as each other, locking in an invariant the original Node service actually violated (its PDF and PNG/JPEG watermarks rotated in visually opposite directions, a byproduct of SVG/CSS and Pillow defining a positive rotation angle in opposite visual senses).

### SSRF guard (`tests/unit/test_url_guard.py`)

- **Positive:** a valid `http://` renderer URL is accepted; a public hostname/IP is not flagged as private; the explicitly-configured, trusted renderer host is allowed through the request filter; `data:`/`blob:` in-page URLs are allowed (they never hit the network).
- **Negative:** a `file://` renderer URL is rejected outright; the cloud metadata IP (`169.254.169.254`) and `metadata.google.internal` are blocked; loopback/private/link-local IPv4 ranges (`127.0.0.1`, `10.x`, `172.16–31.x`, `192.168.x`, `169.254.x`) are flagged private; `file://` and `ftp://` outgoing requests are blocked; an arbitrary internal-looking host that is *not* the trusted renderer host is blocked; IPv6 loopback (`::1`), link-local (`fe80::`), and unique-local (`fd00::`) addresses are blocked — a case the original Node test suite never actually exercised, closed during this migration.

### S3 storage backend — bucket creation (`tests/unit/test_s3_backend.py`)

`ensure_bucket`'s original `except ClientError: pass` swallowed every S3 error uniformly, including real failures (bad credentials, permission denial) — not just the benign "bucket already exists" race its own comment claimed to handle. It now inspects the actual error code.

- **Positive:** a fresh bucket creation succeeds and calls through cleanly; the two error codes S3/MinIO actually return for an already-existing bucket (`BucketAlreadyOwnedByYou`, `BucketAlreadyExists`) are swallowed, preserving idempotent bucket creation.
- **Negative:** any other `ClientError` — `AccessDenied`, `InvalidAccessKeyId`, `SignatureDoesNotMatch`, or an empty/unrecognized code — now propagates instead of being silently discarded.

### Global unhandled-exception handling (`tests/unit/test_main_error_handling.py`)

Every route in this service returns a JSON error body on failure via `HTTPException`; previously an exception that wasn't already caught and converted somewhere had no such guarantee and would fall through to Starlette's bare default 500. A catch-all `@app.exception_handler(Exception)` in `app/main.py` now guarantees the same JSON shape and a server-side log for anything that reaches it.

- **Positive:** an unhandled exception is logged with the request's method and path (asserted via `caplog`), so an on-call engineer can find it without a client-supplied trace ID.
- **Negative:** the response body is always the fixed, generic `{"detail": "Internal server error"}` regardless of the underlying exception — the real exception message/type is never echoed back to the caller, even when it might contain internal detail.
