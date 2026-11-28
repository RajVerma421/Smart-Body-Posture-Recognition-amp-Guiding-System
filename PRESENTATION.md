# College Major Project Presentation (10-slide outline)

## Slide 1 — Title
**Smart Body Posture Recognition & Guiding System**  
Presented by: [Your Name / Team] · Department: [Department] · Guide: [Guide Name]

## Slide 2 — Problem
- Students and computer users may sit for long periods.
- Poor alignment can go unnoticed during focused work.
- Manual self-checks and ordinary reminders do not observe posture.

## Slide 3 — Objective
- Use a laptop webcam to estimate visible body landmarks.
- Give simple, real-time posture awareness feedback.
- Keep the system low-cost, local, and easy to use.

## Slide 4 — Proposed Solution
- Capture a webcam frame in a background worker.
- Detect pose landmarks with MediaPipe Pose Landmarker (Tasks API).
- Apply confidence-weighted alignment rules with multi-frame smoothing.
- Use nose/eyes/ears for a stable head centre; skip the hip/back check when hips are out of frame.
- Show status, indicator and guidance in a web dashboard (with Demo mode fallback).

## Slide 5 — Architecture
Webcam → OpenCV → MediaPipe Pose Landmarker → Posture Analyzer → Background Worker → Flask API/Video Feed → Web Dashboard

## Slide 6 — Technology Stack
Python, Flask, OpenCV, MediaPipe Pose, HTML, CSS, JavaScript, pytest.

## Slide 7 — Demo / Screenshots
Insert your own screenshots showing: (1) dashboard, (2) detected landmarks, (3) posture guidance, (4) response when the body is not visible.

## Slide 8 — Testing
- Health endpoint responds successfully and all 21 tests pass.
- Analyzer output has the expected fields and detects head/shoulder/upper-back issues.
- Low landmark visibility still gives guidance with a lighting hint; missing points ask the user to adjust, and smoothing prevents flicker.
- Camera Start/Stop/Demo commands and the MJPEG stream are verified.
- Manual webcam test confirms live display and feedback.

## Slide 9 — Limitations and Future Scope
- Heuristic thresholds are not medically validated.
- Results depend on lighting, camera angle, and landmark visibility.
- Future: calibration, break reminders, opt-in summaries, and dataset-based evaluation.

## Slide 10 — Conclusion
The project demonstrates an accessible computer-vision pipeline for posture awareness using a normal laptop. It is a prototype for educational use, not a medical diagnostic system.

### Demo script (about 60 seconds)
1. Start `.\.venv\Scripts\python.exe app.py` and open `http://127.0.0.1:5000`.
2. Sit in view so your head and shoulders can be detected by the laptop camera; no full-body view is needed.
3. Show the landmarks, indicator and live status panel.
4. Move partly out of view to demonstrate the adjustment message.
5. Click **Demo mode** to show the fallback when no webcam is available.
6. Explain that the system processes video locally and uses simple rules.
