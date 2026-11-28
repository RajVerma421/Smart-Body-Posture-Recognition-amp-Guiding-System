# Smart Body Posture Recognition & Guiding System

A local, webcam-based posture assistant. It estimates body landmarks with MediaPipe Pose, checks simple alignment rules, and shows live guidance in a browser dashboard. No video is uploaded or saved.

## Features

- Live, mirrored **laptop-camera** view with head and shoulder points drawn on the video — no full-body view is needed.
- Contextual framing guide inside the camera view — no separate poster gallery.
- Polished, responsive dashboard with light/dark themes, a presentation focus mode, confidence meter and animated live pipeline.
- Posture status, 0–100 guidance indicator, and per-area alignment feedback.
- More accurate laptop-camera checks: the head centre uses nose, eye and ear points weighted by visibility; ratios are scale-invariant; hip-based back checks are skipped when the hips are cropped out.
- Smoothed status, score and detail bars to avoid flicker from landmark jitter.
- **Start / Stop camera** and **Demo mode** controls (demo works without a webcam).
- Automatic first-run download and local caching of the pose model; works offline afterwards.
- Threaded backend: one worker owns the camera, so multiple browser tabs stay smooth.
- `/health`, `/api/status`, `/api/camera` and `/video_feed` endpoints, plus unit tests.

## Requirements

- Python 3.10+ (tested on **Python 3.14**, Windows 11)
- A webcam (optional — Demo mode works without one)
- Internet access for the first dependency install and first model download

## Quick start (Windows)

PowerShell in this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open **http://127.0.0.1:5000**. A short beginner guide explains what happens; press **Start live guidance** (or **See a demo**) to begin. The camera stays off until you choose. Press `Ctrl+C` in the terminal to stop.

> Use `.\.venv\Scripts\python.exe` (or activate the venv with `.\.venv\Scripts\Activate.ps1`) so the correct packages are used. Running plain `python app.py` may use a different Python installation without these dependencies.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python app.py
```

## Using the dashboard

| Control | What it does |
|---|---|
| **Start camera** | Opens the webcam and starts live pose analysis. |
| **Demo mode** | Runs the analyzer on synthetic landmarks — useful without a webcam or for presentations. |
| **Stop** | Releases the camera and clears the feed. |
| **Focus mode (F)** | Hides the intro and secondary cards for a clean presentation view. |
| **Theme (◐)** | Switches between light and dark themes. |
| **Guide (G)** | Reopens the beginner guide at any time. |

The page explains itself as you use it:

- A **beginner guide** opens on the first visit and is always available from **How it works**.
- The **"What's happening right now"** panel lights up the four steps — capture → body points → alignment checks → guidance — so the work behind the camera is visible.
- The **"Do this now"** card turns the current status into one plain-language correction. A confidence meter shows how clearly the points are seen, and the video shows a badge when body points are found (or when it is still looking for you).

If the webcam or model is unavailable, the app automatically falls back to Demo mode and explains why in the status panel instead of showing a blank page.

The pose model (`models/pose_landmarker.task`, ~5.5 MB) is downloaded on first use. To prepare it in advance:

```bash
.\.venv\Scripts\python.exe scripts/download_model.py
```

## Configuration

All settings are optional environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `POSTURE_CAMERA_INDEX` | `0` | Webcam device index. |
| `POSTURE_CAMERA_WIDTH` / `POSTURE_CAMERA_HEIGHT` | `960` / `540` | Capture resolution. |
| `POSTURE_FPS` | `20` | Processing / stream frame rate. |
| `POSTURE_JPEG_QUALITY` | `82` | Stream JPEG quality. |
| `POSTURE_USE_DEMO` | `0` | Set to `1` to force Demo mode. |
| `POSTURE_MODEL_PATH` | `models/pose_landmarker.task` | Model cache location. |
| `POSTURE_MODEL_URL` | MediaPipe Pose lite | Download URL. |
| `POSTURE_MIN_DETECTION_CONFIDENCE` | `0.6` | Pose detection threshold. |
| `POSTURE_MIN_PRESENCE_CONFIDENCE` | `0.5` | Pose presence threshold. |
| `POSTURE_MIN_TRACKING_CONFIDENCE` | `0.6` | Pose tracking threshold (higher values reject unstable poses). |
| `POSTURE_HOST` / `POSTURE_PORT` | `127.0.0.1` / `5000` | Server bind address. |

PowerShell example:

```powershell
$env:POSTURE_CAMERA_INDEX = 1
.\.venv\Scripts\python.exe app.py
```

## Tests

```bash
.\.venv\Scripts\python.exe -m pytest -q
```

Tests run in Demo mode, so they do not need a camera or model download.

## Architecture

```
Webcam ──> OpenCV capture ──> MediaPipe PoseLandmarker (Tasks API)
                                      │
                                      v
                        posture_analyzer.py (rules)
                                      │
                                      v
                 CameraWorker (background thread, latest JPEG + status)
                                      │
                    Flask routes ─────┴─────> Browser dashboard
```

- `app.py` — Flask application factory, routes and startup.
- `config.py` — environment-driven settings.
- `pose_engine.py` — model provisioning and MediaPipe Tasks wrapper.
- `posture_analyzer.py` — pure, testable alignment rules and smoothing.
- `camera_worker.py` — single owner of camera/model, frame buffer and status.
- `templates/`, `static/` — responsive dashboard.

## Troubleshooting

- **"No webcam found" / camera issue:** on Windows the app validates the first frame and automatically retries with DirectShow if the default backend opens but delivers no frames. If it still fails, close video-call apps, check OS camera permissions, or set `POSTURE_CAMERA_INDEX` to another device. Demo mode remains available.
- **Body found but no score:** weak landmark visibility no longer blocks the check — a score and the available alignment bars are still shown, with a reminder to improve lighting if points are hard to see. The upper-back bar shows "—" when the hips are outside the laptop-camera view instead of guessing a result.
- **First start is slow:** the ~5.5 MB model is downloading once. Check your connection or run `scripts/download_model.py`.
- **Slow video:** lower `POSTURE_FPS`, resolution, or `POSTURE_JPEG_QUALITY`; close other heavy apps.
- **Poor detection:** improve front lighting and keep your head and shoulders in view; the laptop camera does not need to see your full body.
- **Import errors:** make sure you are using the project virtual environment (`.\.venv\Scripts\python.exe`).

## Limitations

The indicator uses geometric heuristics, not a clinically validated model. Camera angle, lighting, clothing, body shape and partial visibility affect results. It is for education and demonstration only — not for diagnosis or treatment.

See `PROJECT_REPORT.md`, `PRESENTATION.md` and `VIVA_QUESTIONS.md` for college submission preparation.
