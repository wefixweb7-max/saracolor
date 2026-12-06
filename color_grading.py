"""Main tint plus luminance-masked shadow / highlight colour grading."""
import numpy as np

from app.filters.adjustments import luminance

MAIN_TINT_STRENGTH = 0.30
SHADOW_STRENGTH = 0.60     # hue shift pushed into the shadows
SHADOW_LIFT = 0.07         # lifts blacks toward the shadow colour (film "milky" blacks)
HIGHLIGHT_STRENGTH = 0.55

_LUMA = (0.299, 0.587, 0.114)

Color = tuple[float, float, float]


def hex_to_rgb(value: str) -> Color:
    v = value.lstrip("#")
    return tuple(int(v[i:i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore[return-value]


def _luma_of(c: Color) -> float:
    return sum(a * b for a, b in zip(c, _LUMA))


def _smoothstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def shadow_mask(luma: np.ndarray) -> np.ndarray:
    """1.0 in deep shadows, fading to 0 by upper mid-tones."""
    return _smoothstep(1.0 - luma / 0.55)


def highlight_mask(luma: np.ndarray) -> np.ndarray:
    """0 below the lower mid-tones, rising to 1.0 in highlights."""
    return _smoothstep((luma - 0.45) / 0.55)


def apply_main_tint(rgb: np.ndarray, tint: Color, strength: float = MAIN_TINT_STRENGTH) -> None:
    """Multiplicative, brightness-neutral tint: channels are scaled by the tint colour normalised to its luma."""
    lt = max(_luma_of(tint), 0.15)
    gain = np.clip(np.array(tint, dtype=np.float32) / lt, 0.0, 2.2)
    rgb *= (1.0 + strength * (gain - 1.0)).astype(np.float32)
    np.clip(rgb, 0, 1, out=rgb)


def apply_split_tone(rgb: np.ndarray, shadow: Color, highlight: Color) -> None:
    """Colour the shadows and highlights using luminance masks."""
    luma = luminance(rgb)
    s = np.array(shadow, dtype=np.float32)
    h = np.array(highlight, dtype=np.float32)
    s_vec = SHADOW_STRENGTH * (s - _luma_of(shadow)) + SHADOW_LIFT * s
    h_vec = HIGHLIGHT_STRENGTH * (h - _luma_of(highlight))
    rgb += shadow_mask(luma)[..., None] * s_vec.astype(np.float32)
    rgb += highlight_mask(luma)[..., None] * h_vec.astype(np.float32)
    np.clip(rgb, 0, 1, out=rgb)
