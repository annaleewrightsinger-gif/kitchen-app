"""Color fill + blend logic for tinting lip and eyeshadow regions."""
import re

import cv2
import numpy as np

from virtual_makeup.regions import eyeshadow_polygons, lip_polygons

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


def hex_to_bgr(hex_color: str) -> np.ndarray:
    match = _HEX_RE.match(hex_color.strip())
    if not match:
        raise ValueError(f"Invalid hex color: {hex_color!r} (expected e.g. '#B5384D')")
    value = match.group(1)
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return np.array([b, g, r], dtype=np.float64)


def _feathered_mask(shape_hw, polygons_add, polygons_subtract, feather: int) -> np.ndarray:
    mask = np.zeros(shape_hw, dtype=np.uint8)
    for poly in polygons_add:
        cv2.fillPoly(mask, [poly], 255)
    for poly in polygons_subtract:
        cv2.fillPoly(mask, [poly], 0)
    if feather > 0:
        k = feather | 1  # must be odd
        mask = cv2.GaussianBlur(mask, (k, k), 0)
    return mask.astype(np.float64) / 255.0


def _soft_light_blend(base: np.ndarray, color: np.ndarray) -> np.ndarray:
    """Photoshop-style soft-light blend. base/color are float arrays in [0, 1]."""
    low = 2 * base * color + base ** 2 * (1 - 2 * color)
    high = base + (2 * color - 1) * (np.sqrt(np.clip(base, 0, 1)) - base)
    return np.where(color <= 0.5, low, high)


def _feather_size(frame_shape) -> int:
    h, w = frame_shape[:2]
    return max(3, int(min(h, w) * 0.006))


def apply_makeup(
    frame_bgr: np.ndarray,
    landmarks: np.ndarray,
    lipstick_hex: str = "#B5384D",
    eyeshadow_hex: str = "#8B5E83",
    strength: float = 0.35,
) -> np.ndarray:
    """Returns a copy of frame_bgr with lipstick and eyeshadow tinted on.

    Uses a soft-light blend against the original pixels (so skin texture,
    shading, and lighting show through) mixed with the untouched original by
    `strength`, then feathers the region mask so edges don't look like a
    pasted-on sticker.
    """
    strength = float(np.clip(strength, 0.0, 1.0))
    feather = _feather_size(frame_bgr.shape)
    out = frame_bgr.astype(np.float64) / 255.0

    lip_outer, lip_inner = lip_polygons(landmarks)
    lip_mask = _feathered_mask(frame_bgr.shape[:2], [lip_outer], [lip_inner], feather)
    lip_color = hex_to_bgr(lipstick_hex) / 255.0
    lip_blended = _soft_light_blend(out, lip_color)
    lip_alpha = (lip_mask * strength)[..., None]
    out = out * (1 - lip_alpha) + lip_blended * lip_alpha

    left_eye, right_eye = eyeshadow_polygons(landmarks)
    eye_mask = _feathered_mask(frame_bgr.shape[:2], [left_eye, right_eye], [], feather)
    eye_color = hex_to_bgr(eyeshadow_hex) / 255.0
    eye_blended = _soft_light_blend(out, eye_color)
    eye_alpha = (eye_mask * strength)[..., None]
    out = out * (1 - eye_alpha) + eye_blended * eye_alpha

    return np.clip(out * 255.0, 0, 255).astype(np.uint8)
