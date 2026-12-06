"""Film grain: luminance-weighted, frame-relative, deterministic for a given seed."""
import cv2
import numpy as np

GRAIN_REF = 1024    # coarse grain lattice is defined on a 1024px long edge, so preview and export look alike
GRAIN_GAIN = 0.22   # std-dev of grain (in 0..1 units) at grain=100
COARSE_WEIGHT = 0.8
FINE_WEIGHT = 0.6   # sqrt(0.8^2 + 0.6^2) = 1 -> unit variance overall


def make_coarse_grain(h: int, w: int, seed: int) -> np.ndarray:
    """Soft, frame-relative grain clumps as a unit-variance float32 (H, W) map."""
    s = GRAIN_REF / max(h, w)
    gh, gw = max(8, round(h * s)), max(8, round(w * s))
    rng = np.random.default_rng(seed)
    n = rng.standard_normal((gh, gw), dtype=np.float32)
    n = cv2.GaussianBlur(n, (0, 0), 0.9)
    interp = cv2.INTER_CUBIC if w * h > gw * gh else cv2.INTER_AREA
    n = cv2.resize(n, (w, h), interpolation=interp)
    n -= n.mean()
    n /= max(float(n.std()), 1e-6)
    return n


def apply_grain(rgb: np.ndarray, coarse: np.ndarray, amount: float, rng: np.random.Generator) -> None:
    """Add monochrome grain, strongest in mid-tones and gentle in deep shadows / bright highlights."""
    if amount <= 0:
        return
    fine = rng.standard_normal(coarse.shape, dtype=np.float32)
    fine = cv2.GaussianBlur(fine, (0, 0), 0.6)
    fine /= max(float(fine.std()), 1e-6)
    grain = COARSE_WEIGHT * coarse + FINE_WEIGHT * fine
    luma = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    weight = 0.35 + 0.65 * 4.0 * luma * (1.0 - luma)
    sigma = float(amount) / 100.0 * GRAIN_GAIN
    rgb += (grain * weight * sigma)[..., None]
