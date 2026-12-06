"""Basic tonal adjustments. All functions work in-place on float32 RGB arrays in [0, 1]."""
import cv2
import numpy as np

_NEUTRAL = 100.0


def luminance(rgb: np.ndarray) -> np.ndarray:
    """Rec.601 luma, shape (H, W)."""
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


def apply_temperature(rgb: np.ndarray, temperature: float) -> None:
    """-100 (cool/blue) .. +100 (warm/orange): opposing gains on the red and blue channels."""
    t = float(temperature) / 100.0
    if t == 0:
        return
    rgb *= np.array([1 + 0.5 * t, 1 + 0.04 * t, 1 - 0.5 * t], dtype=np.float32)
    np.clip(rgb, 0, 1, out=rgb)


def apply_brightness(rgb: np.ndarray, brightness: float) -> None:
    if brightness == _NEUTRAL:
        return
    rgb *= float(brightness) / _NEUTRAL
    np.clip(rgb, 0, 1, out=rgb)


def apply_contrast(rgb: np.ndarray, contrast: float) -> None:
    """Linear contrast around mid-grey."""
    if contrast == _NEUTRAL:
        return
    rgb -= 0.5
    rgb *= float(contrast) / _NEUTRAL
    rgb += 0.5
    np.clip(rgb, 0, 1, out=rgb)


def apply_saturation(rgb: np.ndarray, saturation: float) -> None:
    """Scale chroma around each pixel's luma so perceived brightness is preserved."""
    if saturation == _NEUTRAL:
        return
    luma = luminance(rgb)[..., None]
    rgb -= luma
    rgb *= float(saturation) / _NEUTRAL
    rgb += luma
    np.clip(rgb, 0, 1, out=rgb)
