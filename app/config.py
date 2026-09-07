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

    # ── Service ──────────────────────────────────────────────────────────
    PORT: int = 8100
    FRONTEND_EXPORT_RENDERER_URL: str = "http://localhost:3000/export-renderer"
    CORS_ORIGINS: str = "*"
    MAX_CONTENT_LENGTH_BYTES: int = 50 * 1024 * 1024

    # ── Internal auth tokens (three distinct trust boundaries — never alias) ─
    # x-internal-export-token, checked on /internal/exports and /internal/thumbnails.
    EXPORT_NODE_INTERNAL_TOKEN: str = "secret_token"
    # x-internal-token, checked on /process and /chart/*.
    SCISKETCH_UTILS_TOKEN: str = "secret_token"
    # x-internal-callback-token, sent BY this service TO Spring. Never checked inbound here.
    EXPORT_CALLBACK_TOKEN: str | None = None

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
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
