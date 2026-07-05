"""Frame-by-frame video processing and audio-preserving remux via ffmpeg."""
import json
import subprocess
import sys

import cv2
import numpy as np

from virtual_makeup.landmarks import FaceLandmarkerWrapper
from virtual_makeup.makeup import apply_makeup


def has_audio_stream(video_path: str) -> bool:
    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=index",
            "-of", "json",
            video_path,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(result.stdout).get("streams", [])
    return len(streams) > 0


def process_preview_frame(
    video_path: str,
    output_path: str,
    lipstick_hex: str,
    eyeshadow_hex: str,
    strength: float,
    model_path: str,
    frame_index: int = None,
) -> int:
    """Processes a single frame and writes it as an image. Returns landmark count
    detected on that frame (0 if no face found)."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {video_path}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if frame_index is None:
        frame_index = total_frames // 2 if total_frames > 0 else 0

    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise RuntimeError(f"Could not read frame {frame_index} from {video_path}")

    with FaceLandmarkerWrapper(model_path=model_path, running_mode="IMAGE") as landmarker:
        landmarks = landmarker.detect(frame)

    if landmarks is None:
        cv2.imwrite(output_path, frame)
        return 0

    result = apply_makeup(frame, landmarks, lipstick_hex, eyeshadow_hex, strength)
    cv2.imwrite(output_path, result)
    return len(landmarks)


def process_video(
    video_path: str,
    output_path: str,
    lipstick_hex: str,
    eyeshadow_hex: str,
    strength: float,
    model_path: str,
) -> None:
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    audio_present = has_audio_stream(video_path)

    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{width}x{height}",
        "-r", str(fps),
        "-i", "pipe:0",
    ]
    if audio_present:
        ffmpeg_cmd += ["-i", video_path]
    ffmpeg_cmd += ["-map", "0:v:0"]
    if audio_present:
        ffmpeg_cmd += ["-map", "1:a:0", "-c:a", "copy"]
    ffmpeg_cmd += [
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
    ]
    if audio_present:
        ffmpeg_cmd += ["-shortest"]
    ffmpeg_cmd += [output_path]

    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    landmarks = None
    frame_idx = 0
    faces_detected = 0
    try:
        with FaceLandmarkerWrapper(model_path=model_path, running_mode="VIDEO") as landmarker:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                timestamp_ms = int(frame_idx * (1000.0 / fps))
                detected = landmarker.detect(frame, timestamp_ms=timestamp_ms)
                if detected is not None:
                    landmarks = detected
                    faces_detected += 1
                if landmarks is not None:
                    frame = apply_makeup(frame, landmarks, lipstick_hex, eyeshadow_hex, strength)
                proc.stdin.write(frame.astype(np.uint8).tobytes())
                frame_idx += 1
                if total_frames > 0 and frame_idx % 100 == 0:
                    pct = 100 * frame_idx / total_frames
                    print(f"\r  processed {frame_idx}/{total_frames} frames ({pct:.1f}%)", end="", file=sys.stderr)
    finally:
        cap.release()
        proc.stdin.close()
        stderr_output = proc.stderr.read().decode(errors="replace")
        proc.wait()

    print(file=sys.stderr)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed (exit {proc.returncode}):\n{stderr_output}")

    if frame_idx == 0:
        raise RuntimeError("No frames were read from the input video.")
    if faces_detected == 0:
        print(
            "Warning: no face was detected in any frame; output video is unmodified.",
            file=sys.stderr,
        )
