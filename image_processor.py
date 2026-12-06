"""Orchestration: validation, decoding, preview/export rendering, encoding."""
import io
import logging
import os
import re
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import Settings
from app.errors import AppError
from app.filters.engine import render_array, resolve_params
from app.filters.presets import PRESETS, get_preset
from app.schemas.filter_schema import ExportRequest, ImageMetadata, PreviewRequest, RenderRequest
from app.services.storage import StorageBackend

logger = logging.getLogger("saracolor")

ALLOWED_FORMATS = {"JPEG": "jpeg", "PNG": "png", "WEBP": "webp"}
MEDIA_TYPES = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
EXTENSIONS = {"jpeg": "jpg", "png": "png", "webp": "webp"}
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_CACHE_SIZE = 24

Pair = tuple[np.ndarray, Optional[np.ndarray]]


@dataclass
class RenderedImage:
    data: bytes
    media_type: str
    extension: str
    width: int
    height: int
    filter_id: str


# ---------------------------------------------------------------- decode / encode helpers

def decode_image(data: bytes) -> Pair:
    """Decode once into (RGB uint8, optional alpha uint8), EXIF orientation applied.

    Avoids full-size copies where nothing needs converting (important for 30+ MP images).
    """
    with Image.open(io.BytesIO(data)) as im:
        if im.getexif().get(0x0112, 1) not in (0, 1):
            im = ImageOps.exif_transpose(im)
        has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        if has_alpha:
            arr = np.asarray(im.convert("RGBA"))
            return np.ascontiguousarray(arr[..., :3]), np.ascontiguousarray(arr[..., 3])
        rgb = im if im.mode == "RGB" else im.convert("RGB")
        return np.ascontiguousarray(np.asarray(rgb)), None


def _resize(rgb: np.ndarray, alpha: Optional[np.ndarray], long_edge: int) -> Pair:
    h, w = rgb.shape[:2]
    if max(h, w) <= long_edge:
        return rgb, alpha
    s = long_edge / max(h, w)
    size = (max(1, round(w * s)), max(1, round(h * s)))
    rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    if alpha is not None:
        alpha = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA)
    return rgb, alpha


def encode_image(rgb: np.ndarray, alpha: Optional[np.ndarray], fmt: str, quality: int) -> bytes:
    buf = io.BytesIO()
    if alpha is not None and fmt in ("png", "webp"):
        img = Image.fromarray(np.dstack([rgb, alpha]), "RGBA")
    elif alpha is not None:  # JPEG has no alpha: flatten onto white
        a = alpha[..., None].astype(np.uint16)
        img = Image.fromarray(((rgb.astype(np.uint16) * a + 255 * (255 - a) + 127) // 255).astype(np.uint8), "RGB")
    else:
        img = Image.fromarray(rgb, "RGB")
    if fmt == "png":
        img.save(buf, "PNG", compress_level=6)
    elif fmt == "jpeg":
        img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True,
                 subsampling=0 if quality >= 90 else 2)
    else:
        img.save(buf, "WEBP", quality=quality, method=4)
    return buf.getvalue()


def _looks_supported(data: bytes) -> bool:
    """Cheap signature sniff for JPEG / PNG / WebP."""
    return (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"))


def _safe_filename(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    base = os.path.basename(name.replace("\\", "/"))
    base = "".join(c for c in base if c.isprintable())[:100].strip()
    return base or None


# ---------------------------------------------------------------- service

class ImageProcessor:
    def __init__(self, settings: Settings, storage: StorageBackend):
        self.settings = settings
        self.storage = storage
        # Pillow only warns at MAX_IMAGE_PIXELS and errors at 2x; our own header check fires first.
        Image.MAX_IMAGE_PIXELS = settings.max_image_pixels * 2
        self._cache: "OrderedDict[str, Pair]" = OrderedDict()
        self._cache_lock = threading.Lock()
        self._render_slots = threading.BoundedSemaphore(settings.max_concurrent_renders)

    # ---- upload
    def ingest(self, data: bytes, filename: Optional[str] = None) -> ImageMetadata:
        s = self.settings
        if not data:
            raise AppError(400, "empty_file", "The uploaded file is empty.")

        try:
            with Image.open(io.BytesIO(data)) as probe:
                fmt, (w0, h0) = probe.format, probe.size
        except Image.DecompressionBombError:
            raise AppError(422, "image_too_large", "Image dimensions are too large.")
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
            if _looks_supported(data):   # right signature but unreadable -> damaged file, not a wrong type
                raise AppError(422, "corrupted_image", "The image file is corrupted or incomplete.")
            raise AppError(415, "unsupported_format", "The file is not a valid JPEG, PNG or WebP image.")
        if fmt not in ALLOWED_FORMATS:
            raise AppError(415, "unsupported_format", "Only JPEG, PNG and WebP images are supported.")
        if min(w0, h0) < s.min_image_dimension:
            raise AppError(422, "image_too_small",
                           f"Image must be at least {s.min_image_dimension}px on each side.")
        if max(w0, h0) > s.max_image_dimension or w0 * h0 > s.max_image_pixels:
            raise AppError(422, "image_too_large",
                           f"Image exceeds the limit of {s.max_image_dimension}px per side "
                           f"or {s.max_image_pixels // 1_000_000} megapixels.")

        try:
            rgb, alpha = decode_image(data)
        except Exception:
            raise AppError(422, "corrupted_image", "The image file is corrupted or incomplete.")

        h, w = rgb.shape[:2]
        base_rgb, base_alpha = _resize(rgb, alpha, s.preview_base_size)
        del rgb, alpha

        image_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc)
        meta = ImageMetadata(
            image_id=image_id, filename=_safe_filename(filename), format=ALLOWED_FORMATS[fmt],
            width=w, height=h, size_bytes=len(data), has_alpha=base_alpha is not None,
            created_at=now, expires_at=now + timedelta(minutes=s.image_ttl_minutes),
        )
        buf = io.BytesIO()
        np.savez(buf, rgb=base_rgb, **({"alpha": base_alpha} if base_alpha is not None else {}))
        try:
            self.storage.put(image_id, "original", data)          # original bytes are never modified
            self.storage.put(image_id, "preview.npz", buf.getvalue())
            self.storage.put(image_id, "meta.json", meta.model_dump_json().encode())
        except OSError:
            self.storage.delete(image_id)
            logger.exception("Storage write failed")
            raise AppError(500, "storage_error", "Could not store the uploaded image.")
        self._cache_put(image_id, (base_rgb, base_alpha))
        return meta

    # ---- lookup
    def _require(self, image_id: str) -> ImageMetadata:
        blob = self.storage.read(image_id, "meta.json") if _ID_RE.match(image_id) else None
        if blob is None:
            self._cache_drop(image_id)
            raise AppError(404, "image_not_found", "Image not found or expired. Please upload it again.")
        self.storage.touch(image_id)
        return ImageMetadata.model_validate_json(blob)

    def _cache_put(self, image_id: str, pair: Pair) -> None:
        with self._cache_lock:
            self._cache[image_id] = pair
            self._cache.move_to_end(image_id)
            while len(self._cache) > _CACHE_SIZE:
                self._cache.popitem(last=False)

    def _cache_drop(self, image_id: str) -> None:
        with self._cache_lock:
            self._cache.pop(image_id, None)

    def _preview_base(self, image_id: str) -> Pair:
        with self._cache_lock:
            hit = self._cache.get(image_id)
            if hit:
                self._cache.move_to_end(image_id)
                return hit
        blob = self.storage.read(image_id, "preview.npz")
        if blob is None:
            raise AppError(404, "image_not_found", "Image not found or expired. Please upload it again.")
        with np.load(io.BytesIO(blob)) as z:
            pair = (z["rgb"], z["alpha"] if "alpha" in z.files else None)
        self._cache_put(image_id, pair)
        return pair

    @staticmethod
    def _params(req: RenderRequest):
        preset = get_preset(req.filter)
        if preset is None:
            raise AppError(422, "unknown_filter", f"Unknown filter '{req.filter}'.",
                           {"available": [p.name for p in PRESETS]})
        return preset, resolve_params(preset, req.intensity, req.adjustments)

    @staticmethod
    def _seed(image_id: str) -> int:
        return int(image_id[:8], 16)

    # ---- render
    def render_preview(self, image_id: str, req: PreviewRequest) -> RenderedImage:
        self._require(image_id)
        preset, params = self._params(req)
        rgb, alpha = self._preview_base(image_id)
        rgb, alpha = _resize(rgb, alpha, req.max_size)
        with self._render_slots:
            out = render_array(rgb, params, seed=self._seed(image_id))
        data = encode_image(out, alpha, req.format, req.quality)
        return RenderedImage(data, MEDIA_TYPES[req.format], EXTENSIONS[req.format],
                             out.shape[1], out.shape[0], preset.id)

    def render_export(self, image_id: str, req: ExportRequest) -> RenderedImage:
        self._require(image_id)
        preset, params = self._params(req)
        blob = self.storage.read(image_id, "original")
        if blob is None:
            raise AppError(404, "image_not_found", "Image not found or expired. Please upload it again.")
        rgb, alpha = decode_image(blob)
        del blob
        with self._render_slots:
            out = render_array(rgb, params, seed=self._seed(image_id))
        del rgb
        data = encode_image(out, alpha, req.format, req.quality)
        return RenderedImage(data, MEDIA_TYPES[req.format], EXTENSIONS[req.format],
                             out.shape[1], out.shape[0], preset.id)
