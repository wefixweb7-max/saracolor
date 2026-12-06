"""Radial (elliptical, frame-following) vignette."""
import math

import numpy as np

VIGNETTE_GAIN = 1.6   # corner darkening at vignette=100 is capped at 95%
INNER_RADIUS = 0.25   # normalised radius where darkening starts


def apply_vignette(rgb: np.ndarray, y0: int, total_h: int, total_w: int, amount: float) -> None:
    """Darken edges. `y0` is the strip's first row so strips of one image stay seamless."""
    if amount <= 0:
        return
    strength = min(0.95, float(amount) / 100.0 * VIGNETTE_GAIN)
    rows = rgb.shape[0]
    ys = (np.arange(y0, y0 + rows, dtype=np.float32) + 0.5) / total_h * 2.0 - 1.0
    xs = (np.arange(total_w, dtype=np.float32) + 0.5) / total_w * 2.0 - 1.0
    d = np.sqrt(ys[:, None] ** 2 + xs[None, :] ** 2) / math.sqrt(2.0)   # 0 centre .. 1 corner
    t = np.clip((d - INNER_RADIUS) / (1.0 - INNER_RADIUS), 0.0, 1.0)
    mask = t * t * (3.0 - 2.0 * t)
    rgb *= (1.0 - strength * mask)[..., None].astype(np.float32)
