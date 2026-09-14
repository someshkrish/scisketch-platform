import pytest

from app.schemas.enums import JobStatus
from app.schemas.thumbnail import ThumbnailRequest
from app.services.rendering import thumbnail_service
from app.services.rendering.thumbnail_service import _resolve_slide_id, run_thumbnail_job


@pytest.mark.parametrize(
    "scene_graph,expected",
    [
        ({"layers": [{"id": "layer-1"}, {"id": "layer-2"}]}, "layer-1"),
        ({"slides": [{"id": "slide-9"}]}, "slide-9"),
        ({}, "poster-root"),
    ],
)
def test_resolve_slide_id(scene_graph, expected):
    assert _resolve_slide_id(scene_graph) == expected


@pytest.fixture
def captured_callbacks(monkeypatch):
    calls = []

    async def fake_report_progress(callback_url, payload, *, settings):
        calls.append(payload)

    monkeypatch.setattr(thumbnail_service, "report_progress", fake_report_progress)
    return calls


async def test_thumbnail_job_completes_and_saves_to_protein_assets_bucket(
    fake_renderer, fake_storage, settings, captured_callbacks
):
    request = ThumbnailRequest(
        sketchId="sketch-1",
        userId="user-1",
        sceneGraph={"slides": [{"id": "slide-1"}]},
        callbackUrl="http://spring/internal/callbacks/thumbnail",
    )

    await run_thumbnail_job(request, renderer=fake_renderer, settings=settings, backend=fake_storage)

    assert captured_callbacks[-1]["status"] == JobStatus.COMPLETED
    expected_key = "sketches/user-1/sketch-1/thumbnail.png"
    assert captured_callbacks[-1]["thumbnailKey"] == expected_key
    assert (settings.S3_BUCKET, expected_key) in fake_storage.objects
    assert len(fake_renderer.capture_thumbnail_calls) == 1
    assert fake_renderer.capture_thumbnail_calls[0]["slide_id"] == "slide-1"


async def test_thumbnail_job_honors_custom_key(fake_renderer, fake_storage, settings, captured_callbacks):
    request = ThumbnailRequest(
        sketchId="sketch-1",
        userId="user-1",
        sceneGraph={},
        callbackUrl="http://spring/internal/callbacks/thumbnail",
        customKey="templates/published-1/thumb.png",
    )

    await run_thumbnail_job(request, renderer=fake_renderer, settings=settings, backend=fake_storage)

    assert captured_callbacks[-1]["thumbnailKey"] == "templates/published-1/thumb.png"


async def test_thumbnail_job_failure_reports_failed(fake_renderer, fake_storage, settings, captured_callbacks):
    async def boom(**kwargs):
        raise RuntimeError("render exploded")

    fake_renderer.capture_thumbnail = boom

    request = ThumbnailRequest(
        sketchId="sketch-1", userId="user-1", sceneGraph={}, callbackUrl="http://spring/x"
    )

    await run_thumbnail_job(request, renderer=fake_renderer, settings=settings, backend=fake_storage)

    assert captured_callbacks[-1]["status"] == JobStatus.FAILED
    assert "render exploded" in captured_callbacks[-1]["error"]
