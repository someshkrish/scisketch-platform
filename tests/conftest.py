import os

# The app starts a shared Chromium on startup; tests use fake renderers, so do not launch a real one.
os.environ.setdefault("BROWSER_PRELOAD", "false")

import os

os.environ.setdefault("SPRING_SERVICE_SECRET", "test-spring-service-secret")
os.environ.setdefault("PLATFORM_SERVICE_SECRET", "test-platform-service-secret")
os.environ.setdefault("EXPORT_OUTPUT_MODE", "local")

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.dependencies.renderer import get_renderer
from app.dependencies.storage import get_storage_backend
from app.interfaces.renderer_port import RenderedSlide, RenderResult
from app.interfaces.storage_backend import SavedObject, StorageBackend
from app.main import app
from app.services.security.service_identity import issue_token


class FakeStorageBackend(StorageBackend):
    """In-memory StorageBackend for tests that don't need real S3 semantics."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.content_types: dict[tuple[str, str], str] = {}
        self.ensured_buckets: set[str] = set()

    def ensure_bucket(self, bucket: str) -> None:
        self.ensured_buckets.add(bucket)

    def save(self, *, bucket: str, key: str, data: bytes, content_type: str) -> SavedObject:
        self.ensure_bucket(bucket)
        self.objects[(bucket, key)] = data
        self.content_types[(bucket, key)] = content_type
        return SavedObject(bucket=bucket, key=key, size_bytes=len(data), content_type=content_type)

    def load(self, *, bucket: str, key: str) -> bytes:
        return self.objects[(bucket, key)]


@pytest.fixture
def settings() -> Settings:
    return get_settings()


@pytest.fixture
def fake_storage() -> FakeStorageBackend:
    return FakeStorageBackend()


class FakeRenderer:
    """RendererPort fake — lets export/thumbnail orchestration tests run with no real
    Playwright/Chromium involved (per the migration plan's DI-based test strategy)."""

    def __init__(self) -> None:
        self.render_slides_calls: list[dict] = []
        self.render_pptx_slides_calls: list[dict] = []
        self.capture_thumbnail_calls: list[dict] = []
        self.measure_slide_calls: list[dict] = []
        self.measure_result: dict = {"canvas": {"width": 960, "height": 672}, "nodes": []}

    async def render_slides(self, **kwargs) -> RenderResult:
        self.render_slides_calls.append(kwargs)
        return RenderResult(
            slides=[
                RenderedSlide(
                    slide_id="slide-1",
                    title="Slide 1",
                    logical_width=1920,
                    logical_height=1080,
                    tiled=False,
                    data=b"\x89PNG\r\n\x1a\nFAKE",
                    mime_type="image/png",
                    is_jpeg=False,
                )
            ]
        )

    async def render_pptx_slides(self, **kwargs) -> RenderResult:
        self.render_pptx_slides_calls.append(kwargs)
        return RenderResult(
            slides=[
                RenderedSlide(
                    slide_id="slide-1",
                    title="Slide 1",
                    logical_width=1920,
                    logical_height=1080,
                    pptx_xml="<xml/>",
                    pptx_media=[],
                )
            ]
        )

    async def measure_slide(self, **kwargs) -> dict:
        self.measure_slide_calls.append(kwargs)
        return self.measure_result

    async def capture_thumbnail(self, **kwargs) -> bytes:
        self.capture_thumbnail_calls.append(kwargs)
        return b"\x89PNG\r\n\x1a\nFAKE_THUMB"


@pytest.fixture
def fake_renderer() -> FakeRenderer:
    return FakeRenderer()


@pytest.fixture
def client(fake_storage: FakeStorageBackend, fake_renderer: FakeRenderer) -> TestClient:
    app.dependency_overrides[get_storage_backend] = lambda: fake_storage
    app.dependency_overrides[get_renderer] = lambda: fake_renderer
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def internal_auth_headers(settings: Settings) -> dict:
    """Every internal route now expects the same caller (Spring) signed with the same secret --
    a single fixture replaces the old utils_auth_headers/export_auth_headers pair, which existed
    only because two separate static tokens used to gate the two route families."""
    token = issue_token(settings.SPRING_SERVICE_SECRET, "scisketch-server")
    return {"x-internal-service-token": token}
