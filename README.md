# Smart Body Posture Recognition & Guiding System

A private, webcam-based posture assistant. It estimates body landmarks with MediaPipe Pose, checks simple alignment rules, and shows live guidance in a browser dashboard. No video is uploaded or saved. It runs either with a local Flask backend or as a static Vercel site where inference happens entirely in the visitor's browser.

## Features

- Live, mirrored **laptop-camera** view with head and shoulder points drawn on the video — no full-body view is needed.
- Contextual framing guide inside the camera view — no separate poster gallery.
- Polished, responsive dashboard with light/dark themes, a presentation focus mode, confidence meter and animated live pipeline.
- Posture status, 0–100 guidance indicator, and per-area alignment feedback.
- More accurate laptop-camera checks: the head centre uses nose, eye and ear points weighted by visibility; ratios are scale-invariant; hip-based back checks are skipped when the hips are cropped out.
- Smoothed status, score and detail bars to avoid flicker from landmark jitter.
- **Start / Stop camera** and **Demo mode** controls (demo works without a webcam).
- Automatic model provisioning: cached on disk for local runs, or fetched by the browser on hosted runs.
- Threaded backend for local runs: one worker owns the camera, so multiple browser tabs stay smooth.
- Shared dashboard and rules: the browser build uses a JavaScript port of the same thresholds and smoothing.
- `/health`, `/api/status`, `/api/camera` and `/video_feed` endpoints for local runs, plus unit tests.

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

## Deploy to Vercel

The hosted version is a **static site**. A serverless function cannot reach a visitor's laptop camera, so `templates/index.html` loads `static/analyzer.js` and `static/browser_engine.js` and runs MediaPipe PoseLandmarker directly in the browser. The page probes `/health`; when no local Python service is found it silently switches to the browser engine.

1. Push this repository to GitHub.
2. In Vercel, choose **Add New → Project** and import the repository.
3. Set **Framework Preset** to **Other** if Vercel does not pick it up automatically. `vercel.json` already sets `framework: null`, skips the Python install step, maps `/` to `templates/index.html`, and caches static assets. `.vercelignore` keeps `app.py` and other local-only Python files out of the upload so Vercel does not try to build a Flask app.
4. Open the deployment over **HTTPS**. Click **Start live guidance** and allow camera access when prompted. Demo mode works without granting camera permission.

Notes:

- Browsers only allow camera access on HTTPS or `localhost`; Vercel provides HTTPS automatically.
- The first live start downloads the pose model and MediaPipe WASM from public CDNs. Later visits use the browser cache.
- Nothing is uploaded: frames, landmarks and the overlay stay in the tab. The model is fetched by the browser, not committed to the repository.
- The local Flask app is unaffected: when `/health` responds, the same page uses the Python/OpenCV engine.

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
Local (Flask)                                   Hosted (Vercel static)
Webcam --> OpenCV --> MediaPipe Pose            Webcam --> getUserMedia --> MediaPipe Tasks
              |            |                                  |            |
              v            v                                  v            v
      posture_analyzer.py rules                        static/analyzer.js rules
              |                                                 |
              v                                                 v
   CameraWorker (thread, MJPEG)                         BrowserEngine + canvas overlay
              |                                                 |
              +--------- Flask routes --> shared dashboard <----+
                         (selected by /health probe)
```

- `app.py` - Flask application factory, routes and startup (local only).
- `config.py` - environment-driven settings for the local engine.
- `pose_engine.py` - model provisioning and MediaPipe Tasks wrapper (local only).
- `posture_analyzer.py` - pure, testable alignment rules and smoothing (source of truth).
- `camera_worker.py` - single owner of camera/model, frame buffer and status (local only).
- `static/analyzer.js` - browser port of the same rules, thresholds and smoothing.
- `static/browser_engine.js` - browser camera, PoseLandmarker, overlay and demo patterns.
- `templates/`, `static/` - responsive dashboard shared by both engines.
- `vercel.json` - static hosting rules for the hosted build.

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
