#!/usr/bin/env python3
"""CLI: apply subtle virtual lipstick + eyeshadow to a talking-head video."""
import argparse
import os
import sys

from virtual_makeup.landmarks import DEFAULT_MODEL_PATH
from virtual_makeup.video import process_preview_frame, process_video

DEFAULT_LIPSTICK = "#B5384D"
DEFAULT_EYESHADOW = "#8B5E83"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Add subtle virtual lipstick and eyeshadow to a talking-head video."
    )
    parser.add_argument("video", help="Path to the input video (mp4/mov).")
    parser.add_argument(
        "-o", "--output",
        help="Output path. Defaults to '<input>_makeup.mp4' (or '<input>_preview.png' with --preview).",
    )
    parser.add_argument(
        "--lipstick", default=DEFAULT_LIPSTICK,
        help=f"Lipstick color as a hex code (default: {DEFAULT_LIPSTICK}).",
    )
    parser.add_argument(
        "--eyeshadow", default=DEFAULT_EYESHADOW,
        help=f"Eyeshadow color as a hex code (default: {DEFAULT_EYESHADOW}).",
    )
    parser.add_argument(
        "--strength", type=float, default=0.35,
        help="Overlay opacity/strength from 0 (invisible) to 1 (strongest). Default: 0.35.",
    )
    parser.add_argument(
        "--preview", action="store_true",
        help="Process and save a single frame instead of the whole video, for quick iteration.",
    )
    parser.add_argument(
        "--preview-frame", type=int, default=None,
        help="Frame index to use in --preview mode (default: middle frame).",
    )
    parser.add_argument(
        "--model", default=DEFAULT_MODEL_PATH,
        help="Path to the MediaPipe face_landmarker.task model file.",
    )
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not os.path.isfile(args.video):
        parser.error(f"Video file not found: {args.video}")
    if not 0.0 <= args.strength <= 1.0:
        parser.error("--strength must be between 0 and 1")
    if not os.path.isfile(args.model):
        parser.error(
            f"Model file not found at {args.model}. "
            "Download it from https://storage.googleapis.com/mediapipe-models/"
            "face_landmarker/face_landmarker/float16/1/face_landmarker.task"
        )

    root, _ = os.path.splitext(args.video)

    if args.preview:
        output_path = args.output or f"{root}_preview.png"
        landmark_count = process_preview_frame(
            args.video, output_path, args.lipstick, args.eyeshadow,
            args.strength, args.model, frame_index=args.preview_frame,
        )
        if landmark_count == 0:
            print("No face detected in the preview frame; wrote the frame unmodified.")
            return 1
        print(f"Detected {landmark_count} face landmarks.")
        print(f"Preview frame saved to {output_path}")
        return 0

    output_path = args.output or f"{root}_makeup.mp4"
    process_video(
        args.video, output_path, args.lipstick, args.eyeshadow,
        args.strength, args.model,
    )
    print(f"Output video saved to {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
