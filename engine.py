"""The SARACOLOR pixel pipeline (pure NumPy / OpenCV, no I/O).

Order: temperature -> brightness -> contrast -> saturation -> main tint
       -> shadow/highlight grading -> vignette -> grain -> intensity blend.

Large images are processed in horizontal strips to bound peak memory; every
per-pixel step uses global coordinates, so strips are seamless.
"""
from dataclasses import dataclass
from typing import Optional

import numpy as np

from app.filters import adjustments as adj
from app.filters import color_grading as cg
from app.filters.film_grain import apply_grain, make_coarse_grain
from app.filters.vignette import apply_vignette
from app.schemas.filter_schema import Adjustments, FilterPreset

STRIP_PIXELS = 1_500_000
DEFAULT_SEED = 0x5A2AC010


@dataclass(frozen=True)
class RenderParams:
    brightness: float
    contrast: float
    saturation: float
    temperature: float
    grain: float
    vignette: float
    tint: cg.Color
    shadow_tint: cg.Color
    highlight_tint: cg.Color
    intensity: float  # 0..1


def resolve_params(preset: FilterPreset, intensity: float, overrides: Optional[Adjustments] = None) -> RenderParams:
    """Combine a preset with optional user overrides (override wins where provided)."""
    o = overrides or Adjustments()

    def pick(field: str):
        v = getattr(o, field)
        return getattr(preset, field) if v is None else v

    return RenderParams(
        brightness=float(pick("brightness")),
        contrast=float(pick("contrast")),
        saturation=float(pick("saturation")),
        temperature=float(pick("temperature")),
        grain=float(pick("grain")),
        vignette=float(pick("vignette")),
        tint=cg.hex_to_rgb(pick("tint")),
        shadow_tint=cg.hex_to_rgb(pick("shadowTint")),
        highlight_tint=cg.hex_to_rgb(pick("highlightTint")),
        intensity=max(0.0, min(1.0, float(intensity) / 100.0)),
    )


def _grade_strip(g, p: RenderParams, y0: int, h: int, w: int, coarse, rng) -> None:
    adj.apply_temperature(g, p.temperature)
    adj.apply_brightness(g, p.brightness)
    adj.apply_contrast(g, p.contrast)
    adj.apply_saturation(g, p.saturation)
    cg.apply_main_tint(g, p.tint)
    cg.apply_split_tone(g, p.shadow_tint, p.highlight_tint)
    apply_vignette(g, y0, h, w, p.vignette)
    if coarse is not None:
        apply_grain(g, coarse, p.grain, rng)


def render_array(rgb: np.ndarray, params: RenderParams, seed: int = DEFAULT_SEED,
                 strip_rows: Optional[int] = None) -> np.ndarray:
    """Apply the pipeline to a uint8 RGB array (H, W, 3); returns a new uint8 array. The input is never modified."""
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("render_array expects a uint8 array of shape (H, W, 3)")
    h, w, _ = rgb.shape
    k = params.intensity
    if k <= 0:
        return rgb.copy()

    coarse = make_coarse_grain(h, w, seed) if params.grain > 0 else None
    rng = np.random.default_rng(seed + 1)
    step = strip_rows or max(16, STRIP_PIXELS // max(w, 1))
    out = np.empty_like(rgb)

    for y0 in range(0, h, step):
        y1 = min(h, y0 + step)
        src = rgb[y0:y1].astype(np.float32)
        src *= 1.0 / 255.0
        g = src.copy()
        _grade_strip(g, params, y0, h, w, None if coarse is None else coarse[y0:y1], rng)
        np.clip(g, 0.0, 1.0, out=g)
        if k < 1.0:                       # intensity: blend between original and fully graded
            g -= src
            g *= k
            g += src
        g *= 255.0
        g += 0.5
        out[y0:y1] = g.astype(np.uint8)
    return out
