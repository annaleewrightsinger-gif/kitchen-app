"""Builds lip and eyeshadow region polygons from detected face landmarks."""
import numpy as np

from virtual_makeup.landmarks import (
    INNER_LIPS,
    LEFT_EYE_UPPER,
    LEFT_EYEBROW_LOWER,
    OUTER_LIPS,
    RIGHT_EYE_UPPER,
    RIGHT_EYEBROW_LOWER,
)

# How far up from the eyelid towards the eyebrow the eyeshadow band extends
# (0 = right on the lash line, 1 = all the way up to the eyebrow).
EYESHADOW_REACH = 0.45
EYESHADOW_CURVE_SAMPLES = 14


def lip_polygons(landmarks: np.ndarray):
    """Returns (outer_polygon, inner_polygon) int32 point arrays.

    The inner polygon is meant to be cut out of the outer fill so an open mouth
    doesn't get lipstick painted across the teeth/mouth interior.
    """
    outer = landmarks[OUTER_LIPS].astype(np.int32)
    inner = landmarks[INNER_LIPS].astype(np.int32)
    return outer, inner


def _resample_curve(points: np.ndarray, n: int) -> np.ndarray:
    """Resamples an open polyline to n evenly-spaced (by arc length) points."""
    pts = np.asarray(points, dtype=np.float64)
    if len(pts) == 1:
        return np.repeat(pts, n, axis=0)
    seg_lengths = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg_lengths)])
    total = cum[-1]
    if total == 0:
        return np.repeat(pts[:1], n, axis=0)
    targets = np.linspace(0, total, n)
    out = np.empty((n, 2), dtype=np.float64)
    for i, t in enumerate(targets):
        idx = np.searchsorted(cum, t)
        idx = min(max(idx, 1), len(cum) - 1)
        t0, t1 = cum[idx - 1], cum[idx]
        frac = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
        out[i] = pts[idx - 1] + frac * (pts[idx] - pts[idx - 1])
    return out


def _eyeshadow_polygon(landmarks: np.ndarray, eye_upper_idx, eyebrow_lower_idx) -> np.ndarray:
    eye_curve = _resample_curve(landmarks[eye_upper_idx], EYESHADOW_CURVE_SAMPLES)
    brow_curve = _resample_curve(landmarks[eyebrow_lower_idx], EYESHADOW_CURVE_SAMPLES)
    top_curve = eye_curve + EYESHADOW_REACH * (brow_curve - eye_curve)
    polygon = np.vstack([eye_curve, top_curve[::-1]])
    return polygon.astype(np.int32)


def eyeshadow_polygons(landmarks: np.ndarray):
    """Returns (left_eye_polygon, right_eye_polygon) int32 point arrays.

    Built adaptively each call from the current landmark positions (not fixed
    pixel offsets), so the band tracks correctly through head rotation.
    """
    left = _eyeshadow_polygon(landmarks, LEFT_EYE_UPPER, LEFT_EYEBROW_LOWER)
    right = _eyeshadow_polygon(landmarks, RIGHT_EYE_UPPER, RIGHT_EYEBROW_LOWER)
    return left, right
