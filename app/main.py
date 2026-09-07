import logging

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import chart_export_job, charts, exports, health, image_processing, thumbnails

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()

app = FastAPI(title="SciSketch Platform")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(image_processing.router)
app.include_router(charts.router)
app.include_router(chart_export_job.router)
app.include_router(exports.router)
app.include_router(thumbnails.router)
