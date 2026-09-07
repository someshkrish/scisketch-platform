"""Public health/root routes — no auth dependency, matching both original services'
before_request/middleware exemptions for these two paths exactly."""
from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "message": "scisketch-platform service is running"}


@router.get("/")
def root() -> dict:
    return {"message": "Welcome to SciSketch Platform API"}
