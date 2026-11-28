"""Background vision worker and thread-safe frame/status buffers.

A single worker owns the webcam and the pose model.  HTTP requests only read
the most recent JPEG and status, which keeps the stream smooth and makes the
app safe with multiple browser tabs open.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from types import SimpleNamespace
from typing import Any

import cv2
import numpy as np

from config import Config
from pose_engine import PoseEngine
from posture_analyzer import THRESHOLDS, StatusSmoother, analyze_landmarks

logger = logging.getLogger(__name__)

DEFAULT_STATUS = {
    "status": "Waiting",
    "message": "Start the camera to begin posture guidance.",
    "score": 0,
    "mode": "idle",
    "state": "stopped",
    "fps": 0.0,
    "camera": 0,
    "error": "",
    "metrics": {},
    "detected": False,
    "landmarks": 0,
    "scenario": "",
    "checked": False,
    "confidence": 0.0,
    "thresholds": dict(THRESHOLDS),
}

DEMO_PATTERNS = (
    {
        "name": "Good posture",
        "ears": ((0.47, 0.30), (0.53, 0.30)),
        "shoulders": ((0.40, 0.48), (0.60, 0.48)),
        "hips": ((0.43, 0.78), (0.57, 0.78)),
    },
    {
        "name": "Head to one side",
        "ears": ((0.58, 0.31), (0.64, 0.31)),
        "shoulders": ((0.40, 0.48), (0.60, 0.48)),
        "hips": ((0.43, 0.78), (0.57, 0.78)),
    },
    {
        "name": "Slouching",
        "ears": ((0.54, 0.34), (0.60, 0.34)),
        "shoulders": ((0.45, 0.50), (0.65, 0.50)),
        "hips": ((0.39, 0.78), (0.53, 0.78)),
    },
    {
        "name": "Uneven shoulders",
        "ears": ((0.49, 0.31), (0.55, 0.31)),
        "shoulders": ((0.40, 0.44), (0.60, 0.52)),
        "hips": ((0.43, 0.78), (0.57, 0.78)),
    },
)

SKELETON = (
    (0, 2), (0, 5), (2, 5), (7, 8), (7, 11), (8, 12),
    (11, 12), (11, 23), (12, 24), (23, 24),
)


class CameraWorker:
    """Owns camera capture, pose detection, JPEG buffering and status."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._engine = PoseEngine(config)
        self._lock = threading.RLock()
        self._frame_ready = threading.Condition(self._lock)
        self._start_lock = threading.Lock()  # serialises start/stop transitions
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._generation = 0
        self._requested_mode = "idle"
        self._status: dict[str, Any] = dict(DEFAULT_STATUS, camera=config.camera_index)
        self._status["updated_at"] = time.time()
        self._frame: bytes | None = None
        self._frame_times: list[float] = []
        self._placeholder = self._make_placeholder("Camera is starting…")

    # ------------------------------------------------------------------ API
    def status(self) -> dict[str, Any]:
        with self._lock:
            data = dict(self._status)
            data["running"] = bool(self._thread and self._thread.is_alive())
        return data

    @property
    def placeholder(self) -> bytes:
        """JPEG shown before the first real frame arrives."""
        return self._placeholder

    def snapshot(self) -> tuple[bytes | None, dict[str, Any]]:
        with self._lock:
            return self._frame, self.status()

    def wait_for_frame(self) -> bytes | None:
        """Block until the next frame (or the frame interval) is available."""
        interval = 1.0 / self.config.target_fps
        with self._frame_ready:
            self._frame_ready.wait(timeout=interval)
            return self._frame

    def start(self, mode: str = "live") -> dict[str, Any]:
        """Start (or switch) the worker. ``mode`` is ``live`` or ``demo``."""
        mode = "demo" if self.config.force_demo or mode == "demo" else "live"
        # Hold this across the whole transition: /video_feed calls
        # ensure_running() and must never create a second camera owner.
        with self._start_lock:
            with self._lock:
                old_thread = self._thread
                if old_thread and old_thread.is_alive() and self._requested_mode == mode:
                    return self.status()
                old_event = self._stop_event
                old_event.set()
                self._generation += 1
                generation = self._generation
                self._stop_event = threading.Event()
                event = self._stop_event
                self._requested_mode = mode
                self._status.update(
                    state="starting",
                    mode=mode,
                    status="Starting camera…",
                    message="Preparing pose estimation. This can take a few seconds on first run.",
                    score=0,
                    error="",
                    metrics={},
                    detected=False,
                    landmarks=0,
                    scenario="",
                    checked=False,
                    confidence=0.0,
                    thresholds=dict(THRESHOLDS),
                )
                self._frame = None
                self._frame_times.clear()
                self._status["fps"] = 0.0
                self._placeholder = self._make_placeholder("Camera is starting…")

            if old_thread and old_thread.is_alive() and old_thread is not threading.current_thread():
                old_thread.join(timeout=2.0)

            self._thread = threading.Thread(
                target=self._run,
                args=(mode, event, generation),
                name="posture-vision-worker",
                daemon=True,
            )
            self._thread.start()
            return self.status()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_event.set()
            self._requested_mode = "idle"
            self._status.update(
                state="stopped",
                mode="idle",
                status="Camera stopped",
                message="Use Start camera to resume live guidance.",
                score=0,
                fps=0.0,
                error="",
                metrics={},
                detected=False,
                landmarks=0,
                scenario="",
                checked=False,
                confidence=0.0,
                thresholds=dict(THRESHOLDS),
            )
            self._frame = None
            self._frame_times.clear()
            self._placeholder = self._make_placeholder("Camera stopped — use Start camera to resume.")
            thread = self._thread

        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        return self.status()

    def ensure_running(self) -> None:
        with self._lock:
            thread = self._thread
            mode = self._requested_mode
        if thread is None or not thread.is_alive():
            self.start("demo" if self.config.force_demo else mode if mode in {"live", "demo"} else "live")

    def close(self) -> None:
        self.stop()
        self._engine.close()

    # ------------------------------------------------------------- internals
    def _publish(self, generation: int, **changes: Any) -> None:
        with self._frame_ready:
            if generation != self._generation:
                return
            self._status.update(changes)
            self._status["updated_at"] = time.time()
            self._frame_ready.notify_all()

    def _publish_frame(self, frame_bgr: np.ndarray, generation: int) -> None:
        ok, encoded = cv2.imencode(
            ".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), self.config.jpeg_quality]
        )
        if not ok:
            return
        with self._frame_ready:
            if generation != self._generation:
                return
            self._frame = encoded.tobytes()
            now = time.time()
            self._frame_times.append(now)
            cutoff = now - 3.0
            while self._frame_times and self._frame_times[0] < cutoff:
                self._frame_times.pop(0)
            if len(self._frame_times) > 1:
                span = self._frame_times[-1] - self._frame_times[0]
                self._status["fps"] = round((len(self._frame_times) - 1) / span, 1) if span else 0.0
            self._frame_ready.notify_all()

    def _open_camera(self) -> Any | None:
        """Open a camera backend that actually delivers frames.

        On Windows the default backend can report ``isOpened() == True`` while
        every ``read()`` fails. A one-frame validation catches that and falls
        back to DirectShow instead of leaving the app stuck at "Camera issue".
        """
        candidates = [None, cv2.CAP_DSHOW] if os.name == "nt" else [None]
        for backend in candidates:
            camera = None
            try:
                camera = (
                    cv2.VideoCapture(self.config.camera_index)
                    if backend is None
                    else cv2.VideoCapture(self.config.camera_index, backend)
                )
                if not camera.isOpened():
                    camera.release()
                    continue
                camera.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.camera_width)
                camera.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.camera_height)
                camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                ok, _ = camera.read()
                if not ok:
                    camera.release()
                    continue
                logger.info(
                    "Camera %s opened via %s.",
                    self.config.camera_index,
                    "DirectShow" if backend is not None else "default backend",
                )
                return camera
            except Exception as exc:
                logger.warning("Could not open camera %s: %s", self.config.camera_index, exc)
                if camera is not None:
                    camera.release()
        return None

    def _fallback(self, generation: int, reason: str) -> None:
        logger.warning("Switching to demo mode: %s", reason)
        self._publish(
            generation,
            state="demo",
            mode="demo",
            status="Demo mode",
            message=f"Live camera unavailable — showing a guided demo. {reason}",
            score=0,
            error=reason,
            metrics={},
            detected=False,
            landmarks=0,
            scenario="",
            checked=False,
            confidence=0.0,
            thresholds=dict(THRESHOLDS),
        )

    def _run(self, mode: str, event: threading.Event, generation: int) -> None:  # noqa: C901
        camera = None
        smoother = StatusSmoother()
        failures = 0
        try:
            if mode == "live":
                ready, error = self._engine.ensure_ready()
                if not ready:
                    self._fallback(generation, error)
                    mode = "demo"
                else:
                    camera = self._open_camera()
                    if camera is None:
                        reason = f"No webcam found at index {self.config.camera_index}."
                        self._fallback(generation, reason)
                        mode = "demo"

            if mode == "live":
                self._publish(
                    generation, state="live", mode="live", status="Waiting",
                    message="Sit where your head and shoulders are visible to the laptop camera.",
                    error="", fps=0.0, detected=False, landmarks=0, checked=False,
                    confidence=0.0, thresholds=dict(THRESHOLDS),
                )
            else:
                self._publish(generation, state="demo", mode="demo", fps=0.0)

            interval = 1.0 / self.config.target_fps
            while not event.is_set():
                cycle_started = time.perf_counter()

                if mode == "live":
                    ok, frame = camera.read()
                    if not ok or frame is None:
                        failures += 1
                        self._publish(
                            generation, status="Camera issue",
                            message="Could not read the webcam. Check camera permissions and other apps using it.",
                            score=0, detected=False, landmarks=0, metrics={},
                            checked=False, scenario="", confidence=0.0,
                            thresholds=dict(THRESHOLDS),
                        )
                        if failures >= 15:
                            camera.release()
                            camera = None
                            self._fallback(generation, "Webcam stopped returning frames.")
                            mode = "demo"
                            smoother.reset()
                            continue
                        event.wait(0.2)
                        continue

                    failures = 0
                    frame = cv2.flip(frame, 1)
                    landmarks = self._engine.detect(frame)
                    if landmarks:
                        analysis = analyze_landmarks(
                            landmarks, frame.shape[1], frame.shape[0], include_metrics=True
                        )
                        self._engine.draw(frame, landmarks)
                    else:
                        landmarks = None
                        analysis = {
                            "status": "Not detected",
                            "message": "Sit where your head and shoulders are visible.",
                            "score": 0,
                            "metrics": {},
                            "checked": False,
                            "confidence": 0.0,
                            "thresholds": dict(THRESHOLDS),
                        }
                else:
                    frame, analysis = self._demo_frame(time.monotonic())
                    landmarks = [None] * 33

                smoothed = smoother.update(analysis)
                self._draw_overlay(frame, smoothed, demo=(mode == "demo"))
                payload = dict(smoothed)
                payload["checked"] = bool(payload.get("checked", False))
                payload["detected"] = bool(landmarks)
                payload["landmarks"] = len(landmarks) if landmarks else 0
                self._publish(generation, **payload)
                self._publish_frame(frame, generation)

                remaining = interval - (time.perf_counter() - cycle_started)
                if remaining > 0:
                    event.wait(remaining)
        except Exception as exc:
            logger.exception("Vision worker stopped unexpectedly.")
            detail = str(exc)
            self._publish(
                generation, state="error", status="Service error",
                message=detail, score=0, error=detail,
                detected=False, landmarks=0, metrics={}, checked=False,
                confidence=0.0, thresholds=dict(THRESHOLDS),
            )
        finally:
            if camera is not None:
                camera.release()
            with self._frame_ready:
                if generation == self._generation and not event.is_set():
                    self._status["state"] = "stopped"

    # ----------------------------------------------------------- UI drawing
    @staticmethod
    def _make_placeholder(text: str) -> bytes:
        frame = np.full((540, 960, 3), 18, dtype=np.uint8)
        cv2.putText(frame, text, (250, 275), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (220, 225, 235), 2, cv2.LINE_AA)
        ok, encoded = cv2.imencode(".jpg", frame)
        return encoded.tobytes() if ok else b""

    @staticmethod
    def _draw_overlay(frame: np.ndarray, result: dict[str, Any], demo: bool = False) -> None:
        height, width = frame.shape[:2]
        status = str(result.get("status", "Waiting"))
        message = str(result.get("message", ""))
        score = int(result.get("score", 0))
        green = status == "Good posture"
        accent = (70, 190, 130) if green else (80, 160, 245) if demo else (70, 150, 240)

        cv2.rectangle(frame, (0, 0), (width, 62), (14, 20, 32), -1)
        cv2.putText(frame, status, (18, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.72, accent, 2, cv2.LINE_AA)
        cv2.putText(frame, message[:78], (18, 51), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (225, 232, 242), 1, cv2.LINE_AA)

        if score > 0:
            cv2.rectangle(frame, (width - 118, 14), (width - 18, 46), (35, 45, 62), -1)
            cv2.putText(frame, f"{score:3d}/100", (width - 108, 37), cv2.FONT_HERSHEY_SIMPLEX,
                        0.65, accent if green else (245, 190, 90), 2, cv2.LINE_AA)

        if demo:
            cv2.rectangle(frame, (16, height - 48), (212, height - 14), (35, 45, 62), -1)
            cv2.putText(frame, "DEMO MODE", (28, height - 24), cv2.FONT_HERSHEY_SIMPLEX,
                        0.6, (245, 190, 90), 2, cv2.LINE_AA)

    def _demo_frame(self, seconds: float) -> tuple[np.ndarray, dict[str, Any]]:
        pattern = DEMO_PATTERNS[int(seconds // 5) % len(DEMO_PATTERNS)]
        width, height = self.config.camera_width, self.config.camera_height
        frame = np.zeros((height, width, 3), dtype=np.uint8)
        for y in range(height):
            frame[y, :, :] = (28 + y // 28, 34 + y // 32, 48 + y // 26)

        points = [SimpleNamespace(x=0.5, y=0.5, visibility=1.0) for _ in range(33)]
        for indices, coords in ((7, pattern["ears"][0]), (8, pattern["ears"][1]),
                                (11, pattern["shoulders"][0]), (12, pattern["shoulders"][1]),
                                (23, pattern["hips"][0]), (24, pattern["hips"][1])):
            points[indices] = SimpleNamespace(x=coords[0], y=coords[1], visibility=0.99)

        # The analyzer uses nose/eyes as the stable head reference, so the demo
        # must provide them too (not just the ears).
        head_x = (pattern["ears"][0][0] + pattern["ears"][1][0]) / 2.0
        head_y = (pattern["ears"][0][1] + pattern["ears"][1][1]) / 2.0 - 0.02
        points[0] = SimpleNamespace(x=head_x, y=head_y, visibility=0.99)
        points[2] = SimpleNamespace(x=head_x - 0.025, y=head_y + 0.01, visibility=0.99)
        points[5] = SimpleNamespace(x=head_x + 0.025, y=head_y + 0.01, visibility=0.99)

        for start, end in SKELETON:
            a, b = points[start], points[end]
            cv2.line(frame, (int(a.x * width), int(a.y * height)),
                     (int(b.x * width), int(b.y * height)), (110, 210, 250), 3, cv2.LINE_AA)
        for index in (0, 2, 5, 7, 8, 11, 12, 23, 24):
            point = points[index]
            cv2.circle(frame, (int(point.x * width), int(point.y * height)), 6, (255, 255, 255), -1, cv2.LINE_AA)

        analysis = analyze_landmarks(points, width, height, include_metrics=True)
        analysis["scenario"] = pattern["name"]
        return frame, analysis
