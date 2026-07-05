# virtual_makeup

CLI that adds subtle virtual lipstick + eyeshadow to talking-head videos, using
MediaPipe Face Landmarker for per-frame face tracking and OpenCV for the
color blending. Original audio is copied through untouched (no re-encode).

## Setup

```
pip install -r virtual_makeup/requirements.txt
python virtual_makeup/download_model.py   # fetches models/face_landmarker.task
```

`ffmpeg` and `ffprobe` must also be on PATH (used for audio-preserving remux).

## Usage

Preview a single frame first (fast, for iterating on colors/strength):

```
python -m virtual_makeup.cli input.mp4 --preview
```

This writes `input_preview.png` next to the source video and prints the
detected landmark count. Once the look is right, process the full video:

```
python -m virtual_makeup.cli input.mp4 -o output.mp4
```

### Options

- `--lipstick #RRGGBB` — lipstick color (default `#B5384D`)
- `--eyeshadow #RRGGBB` — eyeshadow color (default `#8B5E83`)
- `--strength 0..1` — overlay opacity (default `0.35`)
- `--preview` / `--preview-frame N` — process one frame instead of the whole video
- `-o/--output` — output path
- `--model` — path to a `face_landmarker.task` model file
