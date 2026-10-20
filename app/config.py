"""Application settings.

Union of node-microservice's src/config.js and scisketch-utils's app/config.py env vars.
Env var names are kept identical to what docker-compose already sets, so no compose-file
env var renaming is required — only SCISKETCH_UTILS_URL/EXPORT_MICROSERVICE_URL need to be
re-pointed at this service during the Phase C cutover (see migration plan).
"""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    # env_file -> also look at env file for configuration
    # extra="ignore" -> If the environment contains configuration variables that aren't defined in this Settings class, ignore them

    # ── Service ──────────────────────────────────────────────────────────
    PORT: int = 8100
    FRONTEND_EXPORT_RENDERER_URL: str = "http://localhost:3000/export-renderer"
    # The headless page that draws PDB structures with Mol* (MCP protein tools). Defaults to the export renderer's origin.
    FRONTEND_PROTEIN_RENDERER_URL: str | None = None
    CORS_ORIGINS: str = "*"
    MAX_CONTENT_LENGTH_BYTES: int = 50 * 1024 * 1024

    # ── Shared headless browser (see app/services/rendering/browser_pool.py) ─
    # Start Chromium with the app and keep it until shutdown (false: launch on first use; tests set this false).
    BROWSER_PRELOAD: bool = True
    # Most tasks (renders, exports, thumbnails) using the browser at once; free memory decides how many of these are really admitted.
    MAX_CONCURRENT_BROWSER_TASKS: int = 3
    # Free container memory a task needs before it is admitted while another is running (an idle service always admits one).
    BROWSER_TASK_MEMORY_MB: int = 250
    # How long a request with a person waiting (slide render/measure, protein) may queue before it is answered 503 "busy".
    BROWSER_QUEUE_WAIT_SECONDS: int = 60
    # Restart the idle browser after this many tasks, or when container memory use is above this fraction of its limit.
    BROWSER_RECYCLE_AFTER_TASKS: int = 200
    BROWSER_RECYCLE_ABOVE_FRACTION: float = 0.8

    # ── Export size limits (small hosts: see LEAN_EXPORT_PLAN.md) ────────
    # Largest picture a render may produce, in megapixels (width x height x pixel ratio squared). 21 MP is 300 dpi for a 1920x1080 slide
    # (and 600 dpi for a 960x540 one); it was measured to fit a 512 MB host, where 28 MP (350 dpi) runs out of memory. Raise it on a bigger
    # host. Over the limit the request is refused, saying which dpi would fit.
    MAX_EXPORT_MEGAPIXELS: float = 21.0
    # A render is drawn in tiles of at most this many physical pixels, so the browser never holds the whole picture.
    EXPORT_TILE_PIXELS: int = 4_000_000
    # The browser frees canvases lazily, so a very long export reloads the page every this many tiles to flush it.
    EXPORT_RELOAD_EVERY_TILES: int = 50

    # ── Internal auth secrets (one per service identity — never alias) ─────
    # Spring signs every outbound call to this service with this secret (x-internal-service-token
    # on /internal/exports, /internal/thumbnails, /process, /chart/*, /chart/export-job); this
    # service verifies against it. See app.services.security.service_identity.
    SPRING_SERVICE_SECRET: str = "dev_spring_service_secret"
    # This service signs its own callbacks to Spring with this secret; Spring verifies against it.
    PLATFORM_SERVICE_SECRET: str = "dev_platform_service_secret"

    # ── Spring ───────────────────────────────────────────────────────────
    SPRING_APPLICATION_URL: str = "http://scisketch-server:8080"

    # ── Storage mode (export outputs) ───────────────────────────────────
    EXPORT_OUTPUT_MODE: str = Field(default="local", pattern="^(local|s3)$")
    EXPORT_OUTPUT_DIR: str = "./tmp/exports"

    # ── S3 / MinIO / R2 ──────────────────────────────────────────────────
    S3_ENDPOINT: str = "http://localhost:9000"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"
    S3_REGION: str = "auto"
    S3_BUCKET: str = "protein-assets"
    S3_BUCKET_DOWNLOAD: str = "sketch-download"

    @property
    def protein_renderer_url(self) -> str:
        if self.FRONTEND_PROTEIN_RENDERER_URL:
            return self.FRONTEND_PROTEIN_RENDERER_URL
        return self.FRONTEND_EXPORT_RENDERER_URL.replace("/export-renderer", "/protein-renderer")

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
