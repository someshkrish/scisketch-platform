import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.services.rendering.browser_pool import get_browser_pool
from app.routers import CHART_ROUTERS, load_router_module, parse_enabled_routers
from app.routers import health

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("scisketch_platform")

settings = get_settings()

enabled_routers = parse_enabled_routers(settings.ENABLED_ROUTERS)

if CHART_ROUTERS.intersection(enabled_routers):
    # Register the bundled chart fonts (Arimo, Roboto, Source Code Pro) and make Arial-compatible Arimo the default for every chart.
    # Without this the font names the editor offers are not known to matplotlib and every chart falls back to DejaVu Sans.
    # Skipped on a host that serves no chart code, so it never imports matplotlib.
    from app.services.fonts.fonts_setup import setup_fonts

    setup_fonts()

@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    """Start the shared Chromium with the app and close it on shutdown. A failed start is not fatal: the first render launches it again."""
    pool = get_browser_pool()
    if settings.BROWSER_PRELOAD:
        try:
            await pool.start()
        except Exception:  # noqa: BLE001
            logger.exception("Could not start Chromium at startup; it will be launched on first use")
    try:
        yield
    finally:
        await pool.stop()


app = FastAPI(title="SciSketch Platform", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Last-resort catch-all: anything a route/service didn't turn into an HTTPException lands
    here instead of uvicorn's bare, non-JSON default 500 -- every route in this service returns
    JSON error bodies, and an unhandled bug shouldn't be the one response shape that doesn't.
    Logs the full traceback (server-side only) since nothing upstream of this handler does."""
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})

app.include_router(health.router)
for _name in enabled_routers:
    app.include_router(load_router_module(_name).router)
logger.info("Serving routers: health, %s", ", ".join(enabled_routers) or "(none)")
