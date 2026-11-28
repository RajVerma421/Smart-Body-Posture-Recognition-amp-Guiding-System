"""MediaPipe Pose Landmarker wrapper with automatic model provisioning.

The project uses the modern MediaPipe Tasks API (``PoseLandmarker``).  The
model file is downloaded once on first use and cached in ``models/``; after
that the application works completely offline.  All failures are reported as
readable messages instead of crashing the web server.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

# MediaPipe uses glog/absl; keep the console useful rather than noisy.
os.environ.setdefault("GLOG_minloglevel", "2")

try:
    import absl.logging as absl_logging

    absl_logging.set_verbosity(absl_logging.ERROR)
except Exception:  # pragma: no cover - optional dependency detail
    pass

try:
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mp_tasks
    from mediapipe.tasks.python import vision as mp_vision

    DEPENDENCY_ERROR = ""
except Exception as exc:  # pragma: no cover - depends on the installed environment
    cv2 = None  # type: ignore[assignment]
    mp = None  # type: ignore[assignment]
    mp_tasks = None  # type: ignore[assignment]
    mp_vision = None  # type: ignore[assignment]
    DEPENDENCY_ERROR = f"Computer-vision dependencies are unavailable: {exc}"

logger = logging.getLogger(__name__)
_model_lock = threading.Lock()
MIN_MODEL_BYTES = 1_000_000


def ensure_model(path: Path, url: str, force: bool = False) -> Path:
    """Return a usable model path, downloading it once if necessary."""
    with _model_lock:
        if path.is_file() and path.stat().st_size >= MIN_MODEL_BYTES and not force:
            return path

        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(path.suffix + ".part")
        logger.info("Downloading pose model to %s (first run only)...", path)
        request = urllib.request.Request(url, headers={"User-Agent": "PostureGuide/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    out.write(chunk)
            if partial.stat().st_size < MIN_MODEL_BYTES:
                raise ValueError("Downloaded pose model is too small; the file may be corrupt.")
            os.replace(partial, path)
            logger.info("Pose model ready (%s bytes).", path.stat().st_size)
        except Exception:
            partial.unlink(missing_ok=True)
            raise
        return path


class PoseEngine:
    """Small, failure-tolerant facade over ``PoseLandmarker``."""

    def __init__(self, config: Any) -> None:
        self.config = config
        self._landmarker: Any = None
        self._error = DEPENDENCY_ERROR
        self._last_timestamp_ms = 0

    @property
    def available(self) -> bool:
        return self._landmarker is not None

    @property
    def error(self) -> str:
        return self._error

    def ensure_ready(self) -> tuple[bool, str]:
        """Create the landmarker on demand. Returns ``(ready, error)``."""
        if self._landmarker is not None:
            return True, ""
        if self._error and self._error != DEPENDENCY_ERROR:
            # A failed download is not retried on every frame; use demo mode.
            return False, self._error

        try:
            model_path = ensure_model(self.config.model_path, self.config.model_url)
            options = mp_vision.PoseLandmarkerOptions(
                base_options=mp_tasks.BaseOptions(model_asset_path=str(model_path)),
                running_mode=mp_vision.RunningMode.VIDEO,
                num_poses=1,
                min_pose_detection_confidence=self.config.min_detection_confidence,
                min_pose_presence_confidence=self.config.min_presence_confidence,
                min_tracking_confidence=self.config.min_tracking_confidence,
            )
            self._landmarker = mp_vision.PoseLandmarker.create_from_options(options)
            self._error = ""
            logger.info("MediaPipe Pose Landmarker initialised.")
            return True, ""
        except Exception as exc:
            self._error = f"Pose model could not be loaded: {exc}"
            logger.warning("%s", self._error)
            return False, self._error

    def detect(self, frame_bgr: Any, timestamp_ms: int | None = None) -> list[Any] | None:
        """Return the first detected pose's normalized landmarks, if any."""
        if not self.available:
            return None
        try:
            rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            if timestamp_ms is None:
                timestamp_ms = time.monotonic_ns() // 1_000_000
            # MediaPipe requires strictly increasing timestamps in VIDEO mode.
            timestamp_ms = max(int(timestamp_ms), self._last_timestamp_ms + 1)
            self._last_timestamp_ms = timestamp_ms
            result = self._landmarker.detect_for_video(image, timestamp_ms)
            if result.pose_landmarks:
                return list(result.pose_landmarks[0])
        except Exception as exc:
            logger.warning("Pose detection failed for one frame: %s", exc)
        return None

    def draw(self, frame_bgr: Any, landmarks: list[Any]) -> None:
        """Draw pose landmarks and connections onto an OpenCV BGR frame."""
        if not landmarks or mp_vision is None:
            return
        try:
            mp_vision.drawing_utils.draw_landmarks(
                frame_bgr,
                landmarks,
                mp_vision.PoseLandmarksConnections.POSE_LANDMARKS,
                landmark_drawing_spec=mp_vision.drawing_utils.DrawingSpec(
                    color=(255, 255, 255), thickness=-1, circle_radius=2
                ),
                connection_drawing_spec=mp_vision.drawing_utils.DrawingSpec(
                    color=(120, 220, 255), thickness=2, circle_radius=1
                ),
            )
        except Exception as exc:  # pragma: no cover - drawing is cosmetic
            logger.debug("Could not draw landmarks: %s", exc)

    def close(self) -> None:
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:  # pragma: no cover - best effort cleanup
                pass
            self._landmarker = None
