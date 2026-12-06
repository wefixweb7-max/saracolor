"""SARACOLOR – Color Your Imagination. FastAPI application factory."""
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.routes import router
from app.config import Settings
from app.errors import install_error_handlers
from app.services.image_processor import ImageProcessor
from app.services.storage import LocalTempStorage

logger = logging.getLogger("saracolor")

DESCRIPTION = """
**SARACOLOR – Color Your Imagination.**

Creative photo-editing API: psychedelic colour grading, retro film grain and artistic transformations.
Upload an image, preview any of the six presets with custom adjustments, then export at full resolution.
Originals are never modified; every render is non-destructive.
"""


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(level=logging.INFO)
    storage = LocalTempStorage(settings.temp_dir)
    processor = ImageProcessor(settings, storage)

    async def purge_loop():
        while True:
            try:
                n = await run_in_threadpool(storage.purge_expired, settings.image_ttl_minutes * 60)
                if n:
                    logger.info("Purged %d expired image(s)", n)
            except Exception:
                logger.exception("Purge failed")
            await asyncio.sleep(600)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(purge_loop())
        yield
        task.cancel()

    app = FastAPI(title="SARACOLOR API", version=__version__, description=DESCRIPTION, lifespan=lifespan)
    app.state.settings, app.state.storage, app.state.processor = settings, storage, processor

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Image-Width", "X-Image-Height", "X-Filter"],
    )
    install_error_handlers(app)
    app.include_router(router)

    @app.get("/", include_in_schema=False)
    def root():
        return {"name": "SARACOLOR API", "tagline": "Color Your Imagination.", "version": __version__,
                "docs": "/docs"}

    return app


app = create_app()
