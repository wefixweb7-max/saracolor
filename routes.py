"""REST API routes."""
import base64
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from app import __version__
from app.errors import AppError
from app.filters.presets import PRESETS
from app.schemas.filter_schema import (ErrorResponse, ExportRequest, FilterListResponse, HealthResponse,
                                       ImageMetadata, PreviewRequest)
from app.services.image_processor import ImageProcessor, RenderedImage

router = APIRouter(prefix="/api")

_ALLOWED_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
_NEUTRAL_TYPES = {None, "", "application/octet-stream"}
_CHUNK = 1024 * 1024

_ERRORS = {
    404: {"model": ErrorResponse, "description": "Image not found or expired"},
    422: {"model": ErrorResponse, "description": "Validation error / unknown filter"},
}
_IMAGE_200 = {200: {"description": "Processed image (binary), or JSON when encoding=base64.",
                    "content": {"image/jpeg": {}, "image/png": {}, "image/webp": {}}}}


def get_processor(request: Request) -> ImageProcessor:
    return request.app.state.processor


def _respond(result: RenderedImage, encoding: str, disposition: str) -> Response:
    if encoding == "base64":
        b64 = base64.b64encode(result.data).decode("ascii")
        return JSONResponse({
            "image": f"data:{result.media_type};base64,{b64}",
            "media_type": result.media_type, "width": result.width, "height": result.height,
            "filter": result.filter_id,
        }, headers={"Cache-Control": "no-store"})
    filename = f"saracolor-{result.filter_id}.{result.extension}"
    return Response(content=result.data, media_type=result.media_type, headers={
        "Content-Disposition": f'{disposition}; filename="{filename}"',
        "X-Image-Width": str(result.width), "X-Image-Height": str(result.height),
        "X-Filter": result.filter_id, "Cache-Control": "no-store",
    })


@router.get("/health", response_model=HealthResponse, tags=["System"], summary="API health status")
def health(request: Request):
    ok = request.app.state.storage.healthcheck()
    return HealthResponse(status="ok" if ok else "degraded", service="saracolor-backend",
                          version=__version__, storage="ok" if ok else "unavailable",
                          time=datetime.now(timezone.utc))


@router.get("/filters", response_model=FilterListResponse, tags=["Filters"], summary="List the six filter presets")
def list_filters():
    return FilterListResponse(filters=list(PRESETS))


@router.post("/images/upload", response_model=ImageMetadata, status_code=201, tags=["Images"],
             summary="Upload a JPEG, PNG or WebP image",
             responses={400: {"model": ErrorResponse}, 413: {"model": ErrorResponse},
                        415: {"model": ErrorResponse}, 422: {"model": ErrorResponse}})
async def upload_image(request: Request, file: UploadFile = File(...)):
    if file.content_type not in _ALLOWED_TYPES | _NEUTRAL_TYPES:
        raise AppError(415, "unsupported_format", "Only JPEG, PNG and WebP images are supported.")
    limit = request.app.state.settings.max_upload_bytes
    data = bytearray()
    while chunk := await file.read(_CHUNK):          # stop reading as soon as the limit is exceeded
        data += chunk
        if len(data) > limit:
            raise AppError(413, "file_too_large", f"File exceeds the {limit // (1024 * 1024)} MB upload limit.")
    processor: ImageProcessor = request.app.state.processor
    return await run_in_threadpool(processor.ingest, bytes(data), file.filename)


@router.post("/images/{image_id}/preview", response_model=None, tags=["Images"],
             summary="Render a low-resolution preview", responses={**_IMAGE_200, **_ERRORS})
def preview_image(image_id: str, body: PreviewRequest,
                  encoding: Literal["binary", "base64"] = Query("binary", description="'base64' returns JSON with a data URL."),
                  processor: ImageProcessor = Depends(get_processor)):
    return _respond(processor.render_preview(image_id, body), encoding, "inline")


@router.post("/images/{image_id}/export", response_model=None, tags=["Images"],
             summary="Render the original-resolution image for download", responses={**_IMAGE_200, **_ERRORS})
def export_image(image_id: str, body: ExportRequest,
                 encoding: Literal["binary", "base64"] = Query("binary"),
                 processor: ImageProcessor = Depends(get_processor)):
    return _respond(processor.render_export(image_id, body), encoding, "attachment")
