#!/usr/bin/env python3
"""Downloads the MediaPipe Face Landmarker model used by this tool."""
import os
import sys
import urllib.request

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "face_landmarker.task")


def main() -> int:
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    print(f"Downloading {MODEL_URL} -> {MODEL_PATH}")
    try:
        urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    except OSError as exc:
        print(
            f"Download failed ({exc}). This environment may not have network access; "
            "the face_landmarker.task model must be fetched manually and placed at "
            f"{MODEL_PATH}.",
            file=sys.stderr,
        )
        return 1
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
