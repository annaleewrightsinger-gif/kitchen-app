"""MediaPipe Face Landmarker wrapper and face-region landmark indices.

Landmark index sets below are derived programmatically (see scripts/print_landmark_indices.py
if regeneration is ever needed) from mediapipe.tasks.python.vision.face_landmarker's
FaceLandmarksConnections tables, which encode the canonical 478-point face mesh topology.
"""
import os

import mediapipe as mp
import numpy as np
from mediapipe.tasks.python.core.base_options import BaseOptions
from mediapipe.tasks.python.vision.core.vision_task_running_mode import (
    VisionTaskRunningMode,
)
from mediapipe.tasks.python.vision.face_landmarker import (
    FaceLandmarker,
    FaceLandmarkerOptions,
)

DEFAULT_MODEL_PATH = os.path.join(
    os.path.dirname(__file__), "models", "face_landmarker.task"
)

# Outer and inner lip contours, ordered as closed loops.
OUTER_LIPS = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185]
INNER_LIPS = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308, 415, 310, 311, 312, 13, 82, 81, 80, 191]

# Upper-eyelid arcs, ordered outer-corner -> inner-corner.
RIGHT_EYE_UPPER = [33, 246, 161, 160, 159, 158, 157, 173, 133]
LEFT_EYE_UPPER = [263, 466, 388, 387, 386, 385, 384, 398, 362]

# Lower eyebrow edge (the arc nearest the eye), ordered outer -> inner to match the
# eyelid arcs above so the two curves can be paired point-for-point when building
# the eyeshadow band.
RIGHT_EYEBROW_LOWER = [46, 53, 52, 65, 55]
LEFT_EYEBROW_LOWER = [276, 283, 282, 295, 285]


class FaceNotDetectedError(Exception):
    pass


class FaceLandmarkerWrapper:
    """Thin wrapper around mediapipe's FaceLandmarker task.

    Use running_mode="VIDEO" for a video stream (enables mediapipe's own temporal
    tracking/smoothing across frames, which is what keeps landmarks stable through
    moderate head turns) and "IMAGE" for one-off stills (preview mode).
    """

    def __init__(self, model_path: str = DEFAULT_MODEL_PATH, running_mode: str = "IMAGE"):
        if not os.path.isfile(model_path):
            raise FileNotFoundError(
                f"Face Landmarker model not found at {model_path}. "
                "Download it from "
                "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
                "face_landmarker/float16/1/face_landmarker.task"
            )
        mode = {
            "IMAGE": VisionTaskRunningMode.IMAGE,
            "VIDEO": VisionTaskRunningMode.VIDEO,
        }[running_mode]
        options = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=model_path),
            running_mode=mode,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._running_mode = running_mode
        self._landmarker = FaceLandmarker.create_from_options(options)

    def detect(self, frame_bgr: np.ndarray, timestamp_ms: int = 0):
        """Run detection on a single BGR frame.

        Returns an (N, 2) float array of pixel-space (x, y) landmark coordinates,
        or None if no face was detected.
        """
        h, w = frame_bgr.shape[:2]
        rgb = frame_bgr[:, :, ::-1]
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))

        if self._running_mode == "VIDEO":
            result = self._landmarker.detect_for_video(mp_image, timestamp_ms)
        else:
            result = self._landmarker.detect(mp_image)

        if not result.face_landmarks:
            return None

        landmarks = result.face_landmarks[0]
        pts = np.array([(lm.x * w, lm.y * h) for lm in landmarks], dtype=np.float64)
        return pts

    def close(self):
        self._landmarker.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
