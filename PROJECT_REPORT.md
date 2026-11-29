# Smart Body Posture Recognition & Guiding System
## Major Project Report (Editable Draft)

### Abstract
Poor sitting posture during study and computer work may cause discomfort over time. This project presents a webcam-based Smart Body Posture Recognition & Guiding System that estimates body landmarks and provides immediate, simple feedback. The application uses Python, OpenCV, MediaPipe Pose, Flask, and a responsive web dashboard. It also provides a static hosted build that runs the same rules directly in the browser. The webcam stream is processed on the user's device. A rule-based analyzer checks selected landmark alignment and displays a posture status, a simple indicator, and corrective guidance. The prototype is inexpensive and easy to demonstrate because it needs only a laptop and webcam. Its results depend on camera placement and visibility, so it is intended for educational demonstration rather than medical assessment.

### 1. Introduction
Students and computer users can remain seated for long periods without noticing that their head or shoulders have moved out of a comfortable alignment. A simple visual reminder may help users become more aware of their posture. This project demonstrates a low-cost computer-vision approach without requiring a wearable device or dedicated sensor.

### 2. Problem Statement
Manual posture monitoring is inconsistent and users may not notice when they begin to slouch. The goal is to create a simple, laptop-based application that observes visible body landmarks and displays understandable posture guidance in near real time.

### 3. Objectives
- Detect major body landmarks using a webcam.
- Analyze basic head, shoulder, and torso alignment.
- Show status and guidance on a clean dashboard.
- Keep the video processing on the user's computer, whether running locally or from a hosted URL.
- Build a project that is straightforward to run, explain, and extend.

### 4. Scope
The current version is a prototype for a seated user with the upper body visible. It supports live visualization and basic rule-based feedback. It does not identify a person, store recordings, or provide medical diagnosis. It is not intended to replace professional advice.

### 5. Existing and Proposed System
**Existing approach:** users self-check their posture or use reminders that do not observe body alignment.

**Proposed approach:** the webcam supplies frames; MediaPipe Pose Landmarker (Tasks API) finds body landmarks; a small rules module checks relative positions; the newest frame and status reach the dashboard. Locally, a background worker publishes the MJPEG stream through Flask. On the static hosted build, the camera stream, landmark detection and canvas overlay run in the browser tab. The pose model is cached locally or by the browser after first download, and a demo mode keeps the prototype demonstrable without a webcam. No extra hardware is required.

### 6. Tools and Technologies
| Technology | Purpose |
|---|---|
| Python | Application logic |
| Flask | Local web server, JSON status endpoint and video stream |
| OpenCV | Local webcam capture and drawing |
| MediaPipe Pose / Tasks Vision | Body landmark estimation (Python locally, JavaScript on Vercel) |
| HTML/CSS/JavaScript | Shared dashboard interface and browser engine |
| Vercel | Static hosting for the browser-only deployment |
| pytest | Unit tests for analyzer behaviour |

### 7. System Architecture
- **Local:** Webcam → OpenCV capture → MediaPipe Pose Landmarker → Posture rule analyzer → Background worker → Flask video/status endpoints → Shared browser dashboard.
- **Hosted:** Webcam → `getUserMedia` → MediaPipe Tasks in the browser → `analyzer.js` rules → Canvas overlay → Shared browser dashboard.
The dashboard probes `/health` and automatically selects the available engine.

### 8. Methodology
1. The camera is opened on device after the user clicks Start; locally this is done by a background worker, and on Vercel by `getUserMedia` in the tab.
2. Frames are mirrored for a natural preview (locally with OpenCV, in the browser with a canvas transform) and converted to RGB where needed.
3. MediaPipe Pose Landmarker (modern Tasks API) estimates 33 body landmarks.
4. Estimate a confidence value from landmark visibility; weak visibility adds a lighting hint but does not block a usable check.
5. Calculate normalized, scale-invariant alignment features for the head (nose, eyes and ears), shoulders, and hips when the hips are visible.
6. Apply simple thresholds and smooth the score, detail bars and status to reduce flicker; the hip/back bar is left blank instead of guessed when the hips are cropped out.
7. Draw landmarks and status on the frame. Locally the latest JPEG is cached and streamed; on Vercel the canvas draws the video and overlay directly.
8. Refresh the status panel from the local JSON endpoint or the in-browser engine; Start/Stop and Demo controls use the same engine interface on both deployments.

### 9. Implementation Modules
- `app.py`: Flask application factory, HTTP routes, and server startup.
- `config.py`: environment-driven configuration (camera, frame rate, model, thresholds).
- `pose_engine.py`: pose model download/caching and MediaPipe Tasks wrapper.
- `camera_worker.py`: background camera/pose worker, thread-safe frame and status buffers, demo mode.
- `posture_analyzer.py`: isolated rule-based analysis logic and status smoothing.
- `templates/index.html`: shared dashboard structure with camera controls and plain asset paths.
- `static/style.css`: responsive dashboard design.
- `static/script.js`: engine selection, status updates and controls.
- `static/analyzer.js`: browser port of the rules, thresholds and smoothing.
- `static/browser_engine.js`: browser camera, PoseLandmarker, canvas overlay and demo.
- `vercel.json`: static hosting configuration for the deployed build.
- `scripts/download_model.py`: optional pre-download of the pose model for local runs.
- `tests/`: analyzer, smoothing, and Flask endpoint tests.

### 10. Testing Plan
| Test | Expected result |
|---|---|
| Application health endpoint | Returns JSON with `ok: true` |
| Clear view of upper body | Landmarks and a posture status appear |
| Body landmarks not visible | Dashboard asks the user to adjust position |
| Webcam unavailable | Application falls back to Demo mode and explains why |
| Camera control endpoints | Start, Demo and Stop commands return valid JSON; invalid actions return HTTP 400 |
| MJPEG stream | `/video_feed` returns multipart JPEG frames |
| Shared static assets | Dashboard, analyzer and browser engine files are served by Flask and Vercel |
| Vercel config | Root rewrite serves `templates/index.html` as a static page |
| Analyzer unit tests | Tests pass for output shape, visibility handling, issue detection and smoothing |

Before final submission, run the application on the actual demonstration laptop and record screenshots of the running dashboard. Do not claim a measured accuracy unless you evaluate it against a labelled test set.

### 11. Results and Discussion
The prototype is designed to demonstrate the full pipeline from camera input to visible feedback. Results will vary with camera angle, lighting, clothing, visibility, and the user's position. The thresholds are heuristic and should be treated as a demonstration baseline. For the final report, include your own screenshots and a small test table with observations from actual runs.

### 12. Advantages
- Uses common laptop equipment.
- No wearable sensor or additional hardware required.
- Simple dashboard and easy-to-understand feedback.
- Modular code suitable for student-level extension.
- Video processing stays on the device in both local and hosted deployments.

### 13. Limitations
- Rules are not clinically validated.
- A single camera view may not reliably distinguish all posture patterns.
- Camera placement and landmark visibility affect output.
- The indicator is not a medical score and should not be interpreted as one.

### 14. Future Scope
A future version could support different camera positions, calibrated sitting and standing modes, opt-in session summaries, break reminders, a labelled evaluation dataset, threshold tuning, and accessibility improvements.

### 15. Conclusion
The Smart Body Posture Recognition & Guiding System demonstrates how computer vision can be used to build a simple real-time posture awareness tool. By combining MediaPipe Pose with a local Flask service or a browser-side engine and a shared dashboard, it provides an approachable platform for learning about image processing, landmark-based analysis, and web application development. Further testing and calibration are needed before making strong claims about reliability.

### References
1. MediaPipe documentation: https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker
2. OpenCV documentation: https://docs.opencv.org/
3. Flask documentation: https://flask.palletsprojects.com/
4. Python documentation: https://docs.python.org/3/
5. Vercel static deployments: https://vercel.com/docs/deployments/static

**Submission note:** Replace the placeholders in your college's required cover page with your name, roll number, department, guide name, and academic year. Add screenshots and measured test results from your own execution.
