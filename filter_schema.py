"""Pydantic models for requests and responses (camelCase tint names match the preset config)."""
from datetime import datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]


class FilterPreset(BaseModel):
    """A filter preset. `id` is a URL-friendly slug derived from `name`; all other values are the original config."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    tint: HexColor
    shadowTint: HexColor
    highlightTint: HexColor
    brightness: int
    contrast: int
    saturation: int
    temperature: int
    grain: int
    vignette: int


class FilterListResponse(BaseModel):
    filters: list[FilterPreset]


class Adjustments(BaseModel):
    """Optional overrides. Values use the same scale as the presets (100 = neutral for brightness/contrast/saturation)."""

    model_config = ConfigDict(extra="forbid")

    brightness: Optional[float] = Field(None, ge=0, le=200)
    contrast: Optional[float] = Field(None, ge=0, le=200)
    saturation: Optional[float] = Field(None, ge=0, le=300)
    temperature: Optional[float] = Field(None, ge=-100, le=100)
    grain: Optional[float] = Field(None, ge=0, le=100)
    vignette: Optional[float] = Field(None, ge=0, le=100)
    tint: Optional[HexColor] = None
    shadowTint: Optional[HexColor] = None
    highlightTint: Optional[HexColor] = None


class RenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filter: str = Field(..., min_length=1, max_length=64, description="Preset name or id, e.g. 'Acid Trip' or 'acid-trip'.")
    intensity: float = Field(100, ge=0, le=100, description="0 = original image, 100 = full effect.")
    adjustments: Optional[Adjustments] = None


class PreviewRequest(RenderRequest):
    max_size: int = Field(1024, ge=128, le=2048, description="Longest edge of the preview in pixels.")
    format: Literal["jpeg", "webp", "png"] = "jpeg"
    quality: int = Field(80, ge=30, le=100)

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "filter": "Psychedelic Dream",
                    "intensity": 80,
                    "adjustments": {"saturation": 160, "grain": 10, "shadowTint": "#3A00FF"},
                    "max_size": 1024,
                    "format": "jpeg",
                }
            ]
        },
    )


class ExportRequest(RenderRequest):
    format: Literal["png", "jpeg", "webp"] = "png"
    quality: int = Field(92, ge=1, le=100, description="Used for JPEG and WebP.")

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [{"filter": "Retro Sunset", "intensity": 100, "format": "jpeg", "quality": 92}]
        },
    )


class ImageMetadata(BaseModel):
    image_id: str
    filename: Optional[str] = None
    format: Literal["jpeg", "png", "webp"]
    width: int
    height: int
    size_bytes: int
    has_alpha: bool
    created_at: datetime
    expires_at: datetime


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    storage: Literal["ok", "unavailable"]
    time: datetime


class ErrorBody(BaseModel):
    code: str
    message: str
    details: Optional[object] = None


class ErrorResponse(BaseModel):
    error: ErrorBody
